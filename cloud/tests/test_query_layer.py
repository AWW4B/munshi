import json

import pytest
from conftest import FakeAnthropic
from munshi_cloud import answers, catalogue
from munshi_cloud.numbers import parse_amount
from munshi_cloud.planner import Planner
from munshi_protocol import SpecError, validate_spec


@pytest.mark.parametrize(
    "text, expected",
    [("50k", 50_000), ("50,000", 50_000), ("50 hazaar", 50_000), ("2 lakh", 200_000), ("dhai lakh", 250_000), ("sawa sau", 125), ("1.5 crore", 15_000_000), ("dedh lakh", 150_000)],
)
def test_spoken_amounts(text, expected):
    assert parse_amount(f"who owes more than {text} please") == expected


def test_no_amount():
    assert parse_amount("kis ne udhaar dena hai") is None


@pytest.mark.parametrize(
    "question, query_id, params",
    [
        ("Who owes me more than 50,000?", "receivables_over", {"amount": 50_000}),
        ("kis ne mujhe 50 hazaar se zyada dene hain", "receivables_over", {"amount": 50_000}),
        ("aaj ki bikri kitni hai", "sales_today", {}),
        ("pichle mahine ki sale", "sales_last_month", {}),
        ("Low stock items", "low_stock", {}),
        ("which medicines expire soon", "expiring_soon", {}),
        ("kul udhaar kitna hai", "total_receivables", {}),
        ("Top products", "top_products", {}),
        ("Udhaar ageing", "receivables_ageing", {}),
    ],
)
def test_catalogue_matches(question, query_id, params):
    assert catalogue.match(question) == (query_id, params)


def test_unmatched_question_goes_to_planner():
    assert catalogue.match("how many sales did Ahmed make last week") is None


@pytest.mark.parametrize("query_id", sorted(catalogue.QUERIES))
def test_every_catalogue_query_is_a_valid_spec(query_id):
    params = {"amount": 1000} if catalogue.QUERIES[query_id].params else {}
    validate_spec(catalogue.build(query_id, params))


def test_summary_only_uses_result_values_and_declared_units():
    text = answers.summarise(["total_sales", "number_of_sales"], ["pkr", "count"], [[12345.5, 7]], False)
    assert text == "total sales: Rs 12,345.50; number of sales: 7"
    assert answers.summarise(["customer_name", "balance_due"], ["text", "pkr"], [["Bilal Medical", 82000], ["Ahmed", 51000]], True) == (
        "Showing the first 2 records. First: Bilal Medical (balance due Rs 82,000)."
    )
    assert answers.summarise(["x"], ["text"], [], False) == "No matching records found."


def test_units_come_from_the_catalog_not_column_names():
    spec = validate_spec({"dataset": "customer_balances", "select": [{"column": "customer_name"}, {"column": "balance_due", "agg": "sum", "as": "total_customers"}, {"column": "over_credit_limit"}], "group_by": ["customer_name", "over_credit_limit"], "limit": 5})
    assert spec["output_types"] == ["text", "pkr", "bool"]
    assert answers.normalise_rows([["A", 10, 1], ["B", 5, 0]], spec["output_types"]) == [["A", 10, True], ["B", 5, False]]


@pytest.mark.parametrize(
    "question",
    ["which product has the lowest stock over 10", "top 5 customers who owe more than 50k"],
)
def test_matcher_does_not_misread_words_or_amounts(question):
    result = catalogue.match(question)
    assert result is None or result == ("receivables_over", {"amount": 50_000})


def test_catalogue_rejects_missing_amount():
    with pytest.raises(SpecError):
        catalogue.build("receivables_over", {"amount": 0})


async def test_planner_spec_plan_and_request_shape():
    spec = {"dataset": "sales", "select": [{"column": "total", "agg": "sum", "as": "t"}], "filters": [{"column": "customer_name", "op": "contains", "value": "Ahmed"}], "limit": 1}
    fake = FakeAnthropic({"action": "spec", "catalogue_id": "", "amount": 0, "spec_json": json.dumps(spec), "message": ""})
    plan = await Planner(fake).plan("Ahmed ne kitna khareeda?", [("aaj ki bikri", {"dataset": "sales"})])
    assert plan.action == "spec" and plan.spec == spec
    request = fake.requests[0]
    assert request["model"] == "claude-opus-5-5"
    assert request["fallbacks"] == "default"
    assert request["output_config"]["format"]["type"] == "json_schema"
    assert request["messages"][-1] == {"role": "user", "content": "Ahmed ne kitna khareeda?"}
    assert "password" not in request["system"][0]["text"]


async def test_planner_catalogue_and_refusal():
    fake = FakeAnthropic({"action": "catalogue", "catalogue_id": "receivables_over", "amount": 75000, "spec_json": "", "message": ""})
    plan = await Planner(fake).plan("x", [])
    assert (plan.action, plan.catalogue_id, plan.params) == ("catalogue", "receivables_over", {"amount": 75000})
    refused = await Planner(FakeAnthropic({}, stop_reason="refusal")).plan("x", [])
    assert refused.action == "unsupported"
    unknown = await Planner(FakeAnthropic({"action": "catalogue", "catalogue_id": "drop_tables", "amount": 0, "spec_json": "", "message": ""})).plan("x", [])
    assert unknown.action == "unsupported"
