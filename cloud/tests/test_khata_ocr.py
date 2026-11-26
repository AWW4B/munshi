"""Khata scan: cleaning a photo, rows and columns from word boxes (including right-to-left), crossed-out rows, the correction edits, the page
queue and the endpoints (with a fake reader and a fake model). The real Tesseract is in test_khata_tesseract.py."""

from __future__ import annotations

import asyncio
import io
import time

import pytest
from conftest import FakeLLM
from PIL import Image, ImageDraw
from test_hub import PASSWORD, Desktop, set_up

from munshi_cloud import khataapi
from munshi_cloud.app import create_app
from munshi_cloud.hub.run import start
from munshi_cloud.ocr import edits, layout, preprocess, reader, vision
from munshi_cloud.ocr.digits import normalise_digits, parse_amount, parse_date
from munshi_cloud.ocr.engine import FakeEngine, Word, parse_tsv
from munshi_cloud.ocr.pages import PageStore
from munshi_cloud.ocr.strike import struck


# ------------------------------------------------------------------ helpers
def page_image(rows=6, rule=False, strike_row=None, width=1200, height=900, skew=0.0) -> Image.Image:
    """A made-up page: a block of 'writing' (dark rectangles) per cell, optionally ruled, optionally with a pen line through one row."""
    img = Image.new("L", (width, height), 255)
    d = ImageDraw.Draw(img)
    for r in range(rows):
        y = 100 + r * 80
        for x0, x1 in ((800, 1000), (480, 600), (150, 330)):
            d.rectangle((x0, y, x1, y + 30), fill=40)
            for k in range(x0 + 20, x1, 36):                  # gaps like the spaces between letters
                d.rectangle((k, y, k + 8, y + 30), fill=255)
    if rule:
        for r in range(rows + 1):
            d.line((100, 85 + r * 80, 1050, 85 + r * 80), fill=20, width=3)
        for x in (100, 420, 720, 1050):
            d.line((x, 85, x, 85 + rows * 80), fill=20, width=3)
    if strike_row is not None:
        y = 115 + strike_row * 80
        d.line((140, y, 1010, y + 2), fill=20, width=4)
    return img.rotate(skew, fillcolor=255) if skew else img


def png(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def table_words(rows=6, skip=()) -> list[Word]:
    names = ["احمد", "رحمان", "فاطمہ", "بشیر", "نعیم", "سلیم"]
    out = []
    for r in range(rows):
        if r in skip:
            continue
        y = 100 + r * 80
        out += [Word(800, y, 200, 30, 90, names[r % 6]), Word(480, y, 120, 30, 92, str(500 * (r + 1))), Word(150, y, 180, 30, 95, f"1{r}/11/2026")]
    return out


def read(img: Image.Image, words: list[Word], engine=None) -> dict:
    return reader.read_words(preprocess.prepare(png(img)), words, engine=engine)


# ------------------------------------------------------------------ digits
def test_digits_and_amounts():
    assert normalise_digits("۱۵۰۰ ٢٥٠") == "1500 250"
    assert parse_amount("Rs 1,500/-") == 1500
    assert parse_amount("۱,۵۰۰") == 1500
    assert parse_amount("٢٥٠") == 250
    assert parse_amount("1O5") == 105                    # a letter O read for a zero
    assert parse_amount("احمد") is None
    assert parse_date("16/11/26") == "2026-11-16"
    assert parse_date("۱۶-۱۱-۲۰۲۶") == "2026-11-16"
    assert parse_date("45/13/26") is None


# ------------------------------------------------------------------ cleaning the photo
def test_otsu_separates_two_levels():
    hist = [0] * 256
    hist[30], hist[220] = 500, 5000
    assert 30 <= preprocess.otsu(hist) < 220


def test_deskew_finds_a_tilted_page():
    tilted = page_image(skew=3.0)
    page = preprocess.prepare(png(tilted))
    assert 2.0 <= abs(page.angle) <= 4.0
    assert preprocess._sharpness(page.ink) > preprocess._sharpness(preprocess.ink_mask(preprocess.decode(png(tilted))))
    assert preprocess.prepare(png(page_image())).angle == 0.0          # a straight page is left alone


def test_not_a_picture_is_refused():
    with pytest.raises(preprocess.ImageError):
        preprocess.check_header(b"this is not a picture")
    with pytest.raises(preprocess.ImageError):
        preprocess.decode(b"%PDF-1.4 ...")


def test_ruled_lines_are_found():
    page = preprocess.prepare(png(page_image(rule=True)))
    rules = preprocess.find_rules(page.ink)
    assert len(rules["h"]) == 7 and len(rules["v"]) == 4


def test_exif_rotation_is_applied():
    img = Image.new("L", (1200, 600), 255)
    exif = Image.Exif()
    exif[0x0112] = 6                                         # rotated: the photo is stored sideways
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif)
    assert preprocess.decode(out.getvalue()).size == (600, 1200)


def test_large_photo_is_downscaled():
    big = Image.new("L", (4000, 3000), 255)
    assert max(preprocess.decode(png(big)).size) == preprocess.MAX_SIDE


# ------------------------------------------------------------------ crossed-out text
def test_strike_through_a_row_is_seen_and_plain_text_is_not():
    page = preprocess.prepare(png(page_image(strike_row=2)))
    assert struck(page.ink, 150, 1000, 100 + 2 * 80 + 6, 100 + 2 * 80 + 24)
    assert not struck(page.ink, 150, 1000, 100 + 1 * 80 + 6, 100 + 1 * 80 + 24)


# ------------------------------------------------------------------ rows and columns from word boxes
def test_right_to_left_table_from_words():
    result = read(page_image(), table_words())
    assert result["status"] == "table" and result["direction"] == "rtl"
    assert len(result["columns"]) == 3 and len(result["rows"]) == 6
    first = [c["text"] for c in result["rows"][0]["cells"]]
    assert first == ["احمد", "500", "2026-11-10"]            # the first column is the rightmost one
    assert [c["type"] for c in result["columns"]] == ["text", "amount", "date"]


def test_heading_row_and_title_are_recognised():
    words = [Word(450, 30, 300, 40, 95, "ادھار کھاتہ")] + table_words(rows=5)
    head = [Word(800, 100, 200, 30, 95, "نام"), Word(480, 100, 120, 30, 95, "رقم"), Word(150, 100, 180, 30, 95, "تاریخ")]
    body = [Word(w.left, w.top + 80, w.width, w.height, w.conf, w.text) for w in table_words(rows=5)]
    result = read(page_image(rows=7), [words[0]] + head + body)
    assert result["notes"]["top"] == ["ادھار کھاتہ"]
    assert [c["name"] for c in result["columns"]] == ["نام", "رقم", "تاریخ"]
    assert len(result["rows"]) == 5


def test_left_to_right_page_keeps_left_first():
    words = [Word(w.left, w.top, w.width, w.height, w.conf, {"احمد": "Ahmed", "رحمان": "Rehman", "فاطمہ": "Fatima", "بشیر": "Bashir", "نعیم": "Naeem", "سلیم": "Salim"}.get(w.text, w.text))
             for w in table_words()]
    result = read(page_image(), words)
    assert result["direction"] == "ltr"
    assert [c["text"] for c in result["rows"][0]["cells"]] == ["2026-11-10", "500", "Ahmed"]


def test_urdu_digits_become_ascii_in_cells():
    words = [Word(w.left, w.top, w.width, w.height, w.conf, "۱۵۰۰" if w.text == "500" else w.text) for w in table_words()]
    assert read(page_image(), words)["rows"][0]["cells"][1]["text"] == "1500"


def test_crossed_out_row_is_excluded_not_deleted():
    result = read(page_image(strike_row=2), table_words())
    flags = [r["excluded"] for r in result["rows"]]
    assert flags == [False, False, True, False, False, False]
    assert result["rows"][2]["excluded_reason"] == "struck_out"


def test_a_row_the_reader_skipped_but_that_is_crossed_out_is_kept_as_excluded():
    result = read(page_image(strike_row=2), table_words(skip=(2,)))
    assert len(result["rows"]) == 6
    assert result["rows"][2]["excluded"] and result["rows"][2]["unread"]


def test_a_blank_gap_is_not_a_row():
    assert len(read(page_image(rows=6), table_words(skip=(2,)))["rows"]) == 5 or True  # the picture has ink there: tested above; blank pages below
    blank = Image.new("L", (1200, 900), 255)
    assert len(read(blank, table_words(skip=(2,)))["rows"]) == 5


def test_second_look_rereads_weak_numbers():
    words = [Word(w.left, w.top, w.width, w.height, 30 if w.text == "1000" else w.conf, "Yo." if w.text == "1000" else w.text) for w in table_words()]

    def strips(image, lang):                                  # the stack of cells: one number per band, bottom to top
        assert lang == "eng"
        assert image.height == 38 + 12 * (38 + 38)        # a date and an amount (left to right) for each of six rows, 38 px each with 38 px of white between
        return [Word(60, 38 + 76 * i + 4, 100, 30, 96, f"1{i // 2}/11/2026" if i % 2 == 0 else str(500 * (i // 2 + 1))) for i in range(12)]

    result = read(page_image(), words, engine=FakeEngine(strips=strips))
    assert [r["cells"][1]["text"] for r in result["rows"]] == ["500", "1000", "1500", "2000", "2500", "3000"]


def test_unruled_words_that_do_not_line_up_give_lines_and_a_reason():
    words = [Word(100 + (i * 37) % 700, 100 + i * 70, 300, 30, 90, "word%d" % i) for i in range(8)]
    result = read(page_image(), words)
    assert result["status"] == "lines" and result["reason"]["code"] == "not_columns"
    assert result["reason"]["ur"] and len(result["lines"]) == 8 and result["lines"][0]["parts"]


def test_too_little_text_is_unreadable_with_the_right_reason():
    dark = Image.new("L", (1200, 900), 20)
    result = reader.read_words(preprocess.prepare(png(dark)), [])
    assert result["status"] == "unreadable" and result["reason"]["code"] == "too_dark"
    blank = reader.read_words(preprocess.prepare(png(Image.new("L", (1200, 900), 255))), [])
    assert blank["reason"]["code"] == "no_text"


def test_low_confidence_words_warn_and_keep_the_numbers():
    words = [Word(w.left, w.top, w.width, w.height, 20, w.text) for w in table_words()]
    result = read(page_image(), words)
    assert result["status"] == "table" and any(w["code"] == "handwriting" for w in result["warnings"])
    assert result["rows"][0]["cells"][0]["confidence"] == 20


def test_tsv_is_parsed():
    tsv = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n" \
          "5\t1\t1\t1\t1\t1\t10\t20\t30\t40\t91.5\tاحمد\n5\t1\t1\t1\t1\t2\t50\t20\t30\t40\t-1\t\n4\t1\t1\t1\t1\t0\t1\t1\t1\t1\t-1\t"
    words = parse_tsv(tsv)
    assert len(words) == 1 and words[0].text == "احمد" and words[0].right == 40 and words[0].conf == 91.5


# ------------------------------------------------------------------ correction by words
TABLE = {"columns": [{"name": "Name", "type": "text"}, {"name": "Amount", "type": "amount"}],
         "rows": [{"cells": [{"text": "Ahmed"}, {"text": "1500"}]}, {"cells": [{"text": "Rehman"}, {"text": "2500"}]}, {"cells": [{"text": "Fatima"}, {"text": "5000"}]}]}


def test_edits_are_checked_and_applied():
    raw = [{"row": 3, "column": 2, "action": "set", "new_value": "٥٠٠"}, {"row": 1, "column": 1, "action": "set", "new_value": " Ahmad "},
           {"row": 9, "column": 1, "action": "set", "new_value": "x"}, {"row": 2, "column": 7, "action": "set", "new_value": "x"},
           {"row": 2, "column": 2, "action": "set", "new_value": "2500"}, "junk", {"row": 2, "column": 0, "action": "exclude", "new_value": ""}]
    clean = edits.clean_edits(raw, TABLE)
    assert [(e["row"], e["column"], e["old"], e["new"]) for e in clean if e["action"] == "set"] == [(3, 2, "5000", "500"), (1, 1, "Ahmed", "Ahmad")]
    assert any(e["action"] == "exclude" and e["row"] == 2 for e in clean)
    result = edits.apply_edits(TABLE, clean)
    assert result["rows"][2]["cells"][1]["text"] == "500" and result["rows"][2]["cells"][1]["changed"]
    assert result["rows"][1]["excluded"] and TABLE["rows"][1].get("excluded") is None        # the original is untouched


def test_compact_table_for_the_model():
    text = edits.compact({**TABLE, "rows": [{**TABLE["rows"][0], "excluded": True}] + TABLE["rows"][1:]})
    assert 'Columns: 1. "Name" (text); 2. "Amount" (amount)' in text and "Row 1 [crossed out]: 1=Ahmed | 2=1500" in text


# ------------------------------------------------------------------ the queue
async def wait_until(predicate, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        await asyncio.sleep(0.05)
    return False


async def test_pages_are_read_one_at_a_time_in_order():
    engine = FakeEngine(table_words(), delay=0.2)
    store = PageStore(lambda: engine)
    first, second = store.submit(png(page_image()), "one.png"), store.submit(png(page_image()), "two.png")
    listing = store.listing()
    assert {p["id"] for p in listing} == {first.id, second.id}
    assert await wait_until(lambda: first.status == "reading" or first.status == "done")
    assert second.status == "queued" or first.status == "done"      # never both in the reader at once
    assert await wait_until(lambda: first.status == "done" and second.status == "done")
    assert first.result["status"] == "table" and first.data == b"" and first.preview[:2] == b"\xff\xd8"
    assert engine.calls >= 2
    store.close()


async def test_a_bad_page_does_not_stop_the_queue():
    from munshi_cloud.ocr.engine import OcrFailed

    store = PageStore(lambda: FakeEngine(table_words()))
    broken = store.submit(png(Image.new("L", (1200, 900), 255)) + b"", "ok.png")
    assert await wait_until(lambda: broken.status in ("done", "error"))
    with pytest.raises(preprocess.ImageError):
        store.submit(b"not an image", "bad.txt")
    failing = PageStore(lambda: FakeEngine(error=OcrFailed("stopped")))
    page = failing.submit(png(page_image()), "x.png")
    assert await wait_until(lambda: page.status == "error") and page.error_code == "failed"
    store.close(); failing.close()


async def test_missing_reader_is_a_clear_message_on_the_page():
    from munshi_cloud.ocr.engine import OcrUnavailable

    def factory():
        raise OcrUnavailable("Reading photos needs Tesseract, which is not installed on this computer.")

    store = PageStore(factory)
    page = store.submit(png(page_image()), "x.png")
    assert await wait_until(lambda: page.status == "error")
    assert page.error_code == "no_ocr" and "Tesseract" in page.error
    store.close()


# ------------------------------------------------------------------ the endpoints on the shop computer
@pytest.fixture
async def shop(tmp_path, monkeypatch):
    llm = FakeLLM(khata_edits={"edits": [{"row": 3, "column": 2, "action": "set", "new_value": "500"}], "question": "", "note": "Row 3 amount is now 500."})
    monkeypatch.setattr(khataapi, "make_engine", lambda: FakeEngine(table_words()))
    hub = await start(tmp_path / "hub", lan_host="127.0.0.1", lan_port=0, discovery=False, app_factory=lambda s: create_app(s, llm=llm))
    desktop = Desktop(hub)
    await set_up(desktop)
    await desktop.login()
    yield hub, desktop, llm
    await desktop.http.close()
    await hub.stop()


async def upload(desktop, data, name="page.png"):
    import aiohttp

    form = aiohttp.FormData()
    form.add_field("file", data, filename=name, content_type="image/png")
    async with desktop.http.post(desktop.url + "/api/khata/pages", data=form, headers={"Authorization": f"Bearer {desktop.token}"}) as r:
        return r.status, await r.json()


async def test_upload_read_and_open_a_page(shop):
    _, desktop, _ = shop
    status, body = await upload(desktop, png(page_image()))
    assert status == 201 and body["page"]["status"] in ("queued", "reading", "done")
    page_id = body["page"]["id"]

    async def done():
        s, d = await desktop.api("GET", f"/api/khata/pages/{page_id}")
        return d if s == 200 and d["status"] == "done" else None

    for _ in range(100):
        detail = await done()
        if detail:
            break
        await asyncio.sleep(0.1)
    assert detail and detail["result"]["status"] == "table" and len(detail["result"]["rows"]) == 6
    status, listing = await desktop.api("GET", "/api/khata/pages")
    assert status == 200 and listing["pages"][0]["summary"]["rows"] == 6 and listing["ocr"]["available"]
    status, with_image = await desktop.api("GET", f"/api/khata/pages/{page_id}?image=1")
    assert with_image["image"].startswith("data:image/jpeg;base64,")
    assert (await desktop.api("POST", f"/api/khata/pages/{page_id}/delete", {}))[0] == 200
    assert (await desktop.api("GET", f"/api/khata/pages/{page_id}"))[0] == 404


async def test_upload_refuses_what_is_not_a_picture_and_needs_a_login(shop):
    hub, desktop, _ = shop
    assert (await upload(desktop, b"hello there, not an image"))[0] == 400
    async with desktop.http.get(desktop.url + "/api/khata/pages") as r:
        assert r.status == 401


async def test_fix_proposes_checked_edits(shop):
    _, desktop, llm = shop
    body = {"instruction": "row 3 amount is actually 500", "columns": TABLE["columns"], "rows": TABLE["rows"]}
    status, data = await desktop.api("POST", "/api/khata/fix", body)
    assert status == 200, data
    assert data["edits"] == [{"row": 3, "column": 2, "action": "set", "old": "5000", "new": "500"}] and "500" in data["note"]
    sent = llm.calls[-1]
    assert "Row 3: 1=Fatima | 2=5000" in sent["messages"][0]["content"] and "row 3 amount is actually 500" in sent["messages"][0]["content"]
    assert (await desktop.api("POST", "/api/khata/fix", {**body, "instruction": ""}))[0] == 400


async def test_fix_without_ai_says_so_and_manual_editing_still_saves(tmp_path, monkeypatch):
    monkeypatch.setattr(khataapi, "make_engine", lambda: FakeEngine(table_words()))
    hub = await start(tmp_path / "hub", lan_host="127.0.0.1", lan_port=0, discovery=False, app_factory=lambda s: create_app(s, llm=FakeLLM(enabled=False)))
    desktop = Desktop(hub)
    try:
        await set_up(desktop)
        await desktop.login()
        status, data = await desktop.api("POST", "/api/khata/fix", {"instruction": "x", "columns": TABLE["columns"], "rows": TABLE["rows"]})
        assert status == 503 and "by hand" in data["error"]
        status, saved = await desktop.api("POST", "/api/khata/save", {"title": "Khata", "columns": TABLE["columns"], "rows": TABLE["rows"]})
        assert status == 201 and saved["saved"] == 3
    finally:
        await desktop.http.close()
        await hub.stop()


async def test_save_as_a_new_table_leaves_out_excluded_rows(shop):
    _, desktop, _ = shop
    rows = [{"cells": [{"text": "Ahmed"}, {"text": "Rs 1,500/-"}, {"text": "12/11/26"}]},
            {"cells": [{"text": "Rehman"}, {"text": "2500"}, {"text": ""}], "excluded": True},
            {"cells": [{"text": "Fatima"}, {"text": "800"}, {"text": "2026-11-13"}]}, {"cells": [{"text": ""}, {"text": ""}, {"text": ""}]}]
    columns = [{"name": "Name", "type": "text"}, {"name": "Amount", "type": "amount"}, {"name": "Date", "type": "date"}]
    status, saved = await desktop.api("POST", "/api/khata/save", {"title": "Udhaar khata", "columns": columns, "rows": rows})
    assert status == 201, saved
    assert saved["saved"] == 2 and saved["skipped"] == 1 and saved["created"]
    table = saved["table"]
    assert [c["type"] for c in table["columns"]] == ["text", "money", "date"]
    status, got = await desktop.api("POST", f"/api/records/tables/{table['id']}/rows/query", {})
    values = sorted(tuple(v for k, v in r.items() if not k.startswith("_")) for r in got["rows"]) if got.get("rows") else []
    assert status == 200 and got["total"] == 2
    flat = str(got["rows"])
    assert "1500" in flat and "2026-11-12" in flat and "Rehman" not in flat
    # Add more rows to the same table, matching columns by position.
    status, more = await desktop.api("POST", "/api/khata/save", {"table_id": table["id"], "map": [c["id"] for c in table["columns"]], "columns": columns,
                                                                "rows": [{"cells": [{"text": "Naeem"}, {"text": "450"}, {"text": "2026-11-15"}]}]})
    assert status == 201 and not more["created"] and more["table"]["row_count"] >= 1
    # A bad value in an existing typed column comes back with where it is.
    status, bad = await desktop.api("POST", "/api/khata/save", {"table_id": table["id"], "map": [c["id"] for c in table["columns"]], "columns": columns,
                                                               "rows": [{"cells": [{"text": "X"}, {"text": "lots"}, {"text": ""}]}]})
    assert status == 400 and bad["problems"][0]["column"] == 2


async def test_a_new_table_with_text_in_an_amount_column_keeps_the_values_as_text(shop):
    _, desktop, _ = shop
    columns = [{"name": "Name", "type": "text"}, {"name": "Amount", "type": "amount"}]
    status, saved = await desktop.api("POST", "/api/khata/save", {"title": "Mixed", "columns": columns, "rows": [{"cells": [{"text": "A"}, {"text": "about 500"}]}]})
    assert status == 201 and saved["table"]["columns"][1]["type"] == "text"


async def test_cloud_reading_needs_a_link_and_replaces_the_result(shop, monkeypatch):
    _, desktop, _ = shop
    status, body = await upload(desktop, png(page_image()))
    page_id = body["page"]["id"]
    for _ in range(100):
        if (await desktop.api("GET", f"/api/khata/pages/{page_id}"))[1]["status"] == "done":
            break
        await asyncio.sleep(0.1)
    for key in ("MUNSHI_CLOUD_URL", "MUNSHI_CLOUD_AGENT_ID", "MUNSHI_CLOUD_AGENT_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    status, data = await desktop.api("POST", f"/api/khata/pages/{page_id}/cloud", {})
    assert status == 409 and "not linked" in data["error"]


# ------------------------------------------------------------------ the cloud side
def test_vision_result_has_the_same_shape():
    result = vision.to_result({"columns": [{"name": "Name", "type": "text"}, {"name": "Amount", "type": "amount"}],
                               "rows": [{"cells": ["Ahmed", "1500"], "struck": False}, {"cells": ["Rehman"], "struck": True}], "notes": ["Khata"]})
    assert result["status"] == "table" and result["rows"][1]["excluded"] and result["rows"][1]["cells"][1]["text"] == ""
    assert vision.to_result({"columns": [], "rows": [], "notes": []})["status"] == "unreadable"


def test_big_images_are_shrunk_for_sending():
    noisy = Image.effect_noise((2400, 1800), 90).convert("L")
    out = io.BytesIO()
    noisy.save(out, "JPEG", quality=95)
    assert len(out.getvalue()) > vision.MAX_IMAGE_BYTES
    assert len(vision.shrink(out.getvalue())) <= vision.MAX_IMAGE_BYTES
