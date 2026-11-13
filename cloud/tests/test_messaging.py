import hashlib
import hmac
import json

import pytest
from harness import FakeHttp
from munshi_cloud.messaging import MessagingProvider, MetaWhatsApp, TwilioWhatsApp, build_provider, normalise_phone, phone_ref

META_ENV = {"WHATSAPP_ACCESS_TOKEN": "tok-abcdefghijkl", "WHATSAPP_PHONE_NUMBER_ID": "1234567890", "WHATSAPP_APP_SECRET": "app-secret", "WHATSAPP_VERIFY_TOKEN": "verify-me",
            "WHATSAPP_REMINDER_TEMPLATE": "payment_reminder", "WHATSAPP_INVITE_TEMPLATE": "team_invite", "WHATSAPP_BUSINESS_ACCOUNT_ID": "999", "WHATSAPP_TEMPLATE_LANGUAGE": "ur"}


@pytest.mark.parametrize("raw, expected", [
    ("0300-1234567", "923001234567"), ("+92 300 1234567", "923001234567"), ("0092 300 1234567", "923001234567"), ("3001234567", "923001234567"), ("923001234567", "923001234567"),
    ("(0321) 555-0000", "923215550000"), ("042 1234567", None), ("12345", None), ("", None), (None, None), ("+1 415 555 0100", None), ("0400 1234567", None),
])
def test_pakistani_mobile_numbers_are_normalised(raw, expected):
    assert normalise_phone(raw) == expected


def test_phone_reference_is_a_hash_not_the_number():
    ref = phone_ref("923001234567")
    assert "923001234567" not in ref and len(ref) == 12 and ref == phone_ref("923001234567")


def test_build_provider_follows_configuration():
    assert build_provider({}).name == "none" and build_provider({"MUNSHI_WHATSAPP_PROVIDER": "meta"}).name == "meta" and build_provider({"MUNSHI_WHATSAPP_PROVIDER": "TWILIO"}).name == "twilio"
    assert build_provider({"MUNSHI_WHATSAPP_PROVIDER": "nonsense"}).name == "none"


async def test_without_a_provider_every_send_reports_not_configured():
    p = MessagingProvider()
    assert not p.configured and (await p.send_reminder("923001234567", "A", "Rs 1", "S", "ur")).ok is False
    assert (await p.send_invite("923001234567", "S", "CODE", "ur")).ok is False and (await p.validate())[0] is False and (await p.status()).linked is False


def test_meta_reports_exactly_what_is_missing():
    assert MetaWhatsApp({}).missing() == list(MetaWhatsApp.REQUIRED) and not MetaWhatsApp({}).configured
    assert MetaWhatsApp({**META_ENV}).configured and MetaWhatsApp({k: v for k, v in META_ENV.items() if k != "WHATSAPP_APP_SECRET"}).missing() == ["WHATSAPP_APP_SECRET"]


async def test_meta_reminder_is_an_approved_template_with_the_three_variables_in_order():
    http = FakeHttp((200, {"messages": [{"id": "wamid.ABC"}]}))
    result = await MetaWhatsApp(META_ENV, http).send_reminder("923001234567", "Bilal Medical", "Rs 82,000", "Munshi Store", "ur")
    request = http.requests[0]
    assert result.ok and result.provider_id == "wamid.ABC"
    assert request["url"] == "https://graph.facebook.com/v25.0/1234567890/messages" and request["headers"] == {"Authorization": "Bearer tok-abcdefghijkl"}
    assert request["json"] == {"messaging_product": "whatsapp", "to": "923001234567", "type": "template",
                               "template": {"name": "payment_reminder", "language": {"code": "ur"},
                                            "components": [{"type": "body", "parameters": [{"type": "text", "text": "Bilal Medical"}, {"type": "text", "text": "Rs 82,000"}, {"type": "text", "text": "Munshi Store"}]}]}}


async def test_meta_invite_uses_its_own_template_and_the_graph_version_is_configurable():
    http = FakeHttp((200, {"messages": [{"id": "wamid.INV"}]}))
    result = await MetaWhatsApp({**META_ENV, "WHATSAPP_GRAPH_VERSION": "v26.0", "WHATSAPP_TEMPLATE_LANGUAGE": ""}, http).send_invite("923001234567", "Munshi Store", "ABCD-EFGH-JKLM", "en")
    body = http.requests[0]["json"]
    assert result.ok and "/v26.0/" in http.requests[0]["url"] and body["template"]["name"] == "team_invite" and body["template"]["language"]["code"] == "en"
    assert [p["text"] for p in body["template"]["components"][0]["parameters"]] == ["Munshi Store", "ABCD-EFGH-JKLM"]


async def test_meta_errors_are_clean_and_never_echo_the_token():
    http = FakeHttp((400, {"error": {"message": "Template not approved. Bearer tok-abcdefghijkl"}}))
    result = await MetaWhatsApp(META_ENV, http).send_reminder("923001234567", "A", "Rs 1", "S", "ur")
    assert not result.ok and "Template not approved" in result.error and "tok-abcdefghijkl" not in result.error


async def test_meta_missing_config_or_template_never_calls_the_network():
    http = FakeHttp()
    assert (await MetaWhatsApp({}, http).send_reminder("923001234567", "A", "Rs 1", "S", "ur")).error.startswith("Missing:")
    no_invite = {k: v for k, v in META_ENV.items() if k != "WHATSAPP_INVITE_TEMPLATE"}
    assert "No template" in (await MetaWhatsApp(no_invite, http).send_invite("923001234567", "S", "C", "ur")).error
    assert http.requests == []


async def test_meta_network_failure_is_reported_not_raised():
    import aiohttp

    class Down:
        def __call__(self, **kw):
            raise aiohttp.ClientConnectionError("boom")

    assert "network" in (await MetaWhatsApp(META_ENV, Down()).send_reminder("923001234567", "A", "Rs 1", "S", "ur")).error


async def test_status_lists_templates_and_is_cached():
    http = FakeHttp((200, {"display_phone_number": "+92 300 1234567", "verified_name": "Munshi", "quality_rating": "GREEN"}),
                    (200, {"data": [{"name": "payment_reminder", "status": "APPROVED", "language": "ur"}, {"name": "team_invite", "status": "IN_REVIEW", "language": "ur"}]}))
    provider = MetaWhatsApp(META_ENV, http)
    status = await provider.status()
    assert status.linked and status.number == "+92 300 1234567" and [(t["name"], t["status"]) for t in status.templates] == [("payment_reminder", "Approved"), ("team_invite", "In review")]
    assert "fields=display_phone_number" in http.requests[0]["url"] and "/999/message_templates" in http.requests[1]["url"]
    again = await provider.status()
    assert again is status and len(http.requests) == 2                              # the second call did not touch Meta


async def test_a_rejected_token_means_not_linked_with_the_reason():
    http = FakeHttp((401, {"error": {"message": "Invalid OAuth access token."}}))
    status = await MetaWhatsApp(META_ENV, http).status()
    assert not status.linked and "Invalid OAuth" in status.error and status.templates == []


def sign(body: bytes, secret="app-secret") -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_webhook_handshake_and_signature():
    p = MetaWhatsApp(META_ENV)
    assert p.verify_subscription("subscribe", "verify-me", "1158201444") == "1158201444"
    assert p.verify_subscription("subscribe", "wrong", "x") is None and p.verify_subscription("unsubscribe", "verify-me", "x") is None
    assert MetaWhatsApp({}).verify_subscription("subscribe", "", "x") is None       # an unset verify token never matches an empty one
    body = b'{"entry":[]}'
    assert p.verify_signature(body, sign(body)) and not p.verify_signature(body, sign(body, "other")) and not p.verify_signature(body + b" ", sign(body))
    assert not p.verify_signature(body, "") and not p.verify_signature(body, sign(body)[7:]) and not MetaWhatsApp({}).verify_signature(body, sign(body))


def test_event_parsing():
    payload = {"entry": [{"changes": [{"value": {"statuses": [{"id": "wamid.1", "status": "delivered"}, {"id": "wamid.2", "status": "failed", "errors": [{"title": "Not on WhatsApp"}]}],
                                                  "messages": [{"from": "923001234567", "text": {"body": "STOP"}}, {"from": "923009999999", "button": {"text": "Band"}}]}}]}]}
    events = MetaWhatsApp.parse_events(payload)
    assert events == [{"type": "status", "id": "wamid.1", "status": "delivered", "error": ""}, {"type": "status", "id": "wamid.2", "status": "failed", "error": "Not on WhatsApp"},
                      {"type": "inbound", "from": "923001234567", "text": "STOP"}, {"type": "inbound", "from": "923009999999", "text": "Band"}]
    assert MetaWhatsApp.parse_events({}) == [] and MetaWhatsApp.parse_events([]) == []


async def test_twilio_sends_a_content_template_with_basic_auth():
    env = {"TWILIO_ACCOUNT_SID": "ACabc", "TWILIO_AUTH_TOKEN": "tw-token", "TWILIO_WHATSAPP_FROM": "whatsapp:+14155238886", "TWILIO_REMINDER_CONTENT_SID": "HXrem", "TWILIO_INVITE_CONTENT_SID": "HXinv"}
    http = FakeHttp((201, {"sid": "SM123"}), (201, {"sid": "SM124"}))
    provider = TwilioWhatsApp(env, http)
    assert (await provider.send_reminder("923001234567", "Bilal", "Rs 5", "Shop", "ur")).provider_id == "SM123"
    request = http.requests[0]
    assert request["url"] == "https://api.twilio.com/2010-04-01/Accounts/ACabc/Messages.json" and request["headers"]["Authorization"] == "Basic " + __import__("base64").b64encode(b"ACabc:tw-token").decode()
    assert request["data"]["To"] == "whatsapp:+923001234567" and request["data"]["ContentSid"] == "HXrem" and json.loads(request["data"]["ContentVariables"]) == {"1": "Bilal", "2": "Rs 5", "3": "Shop"}
    await provider.send_invite("923001234567", "Shop", "CODE", "ur")
    assert http.requests[1]["data"]["ContentSid"] == "HXinv" and TwilioWhatsApp({}).missing() == list(TwilioWhatsApp.REQUIRED)
    assert (await provider.status()).number == "+14155238886"
