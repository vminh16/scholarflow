"""HTTP contract (docs/02 §5) on a one-page PDF with the fake translator."""

import json
from dataclasses import replace

import pymupdf
import pytest
from fastapi.testclient import TestClient

from scholarflow.adapters.llm_fake import FakeTranslator
from scholarflow.adapters.pdf_parser import PdfParser
from scholarflow.adapters.sqlite_cache import MemoryCache
from scholarflow.api.app import create_app
from scholarflow.core.events import EventBus
from scholarflow.core.glossary import Glossary, Term
from scholarflow.core.pipeline import TranslationService
from scholarflow.core.scheduler import ReadingScheduler


@pytest.fixture
def client(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text(
        (72, 100), "A computational graph is a directed graph of operations.", fontsize=11
    )
    page.insert_text((250, 140), "y = W x", fontname="symb", fontsize=11)
    pdf = tmp_path / "b.pdf"
    doc.save(pdf)
    book = PdfParser().parse(str(pdf))
    glossary = Glossary([Term("computational graph", "đồ thị tính toán")])
    service = TranslationService(FakeTranslator(delay=0), MemoryCache(), glossary)
    scheduler = ReadingScheduler(book, service, EventBus())
    app = create_app(book, pdf, scheduler, tmp_path / "glossary.user.json")
    with TestClient(app) as c:
        c.user_glossary = tmp_path / "glossary.user.json"
        yield c


def wait_translated(client, n):
    for _ in range(200):
        done = client.get("/api/translations").json()
        if len(done) >= n:
            return done
        client.post("/api/focus", json={"index": 0, "last": 1})
    raise AssertionError("nothing translated")


def test_book_pdf_and_display_math_image(client):
    book = client.get("/api/book").json()
    assert [b["kind"] for b in book["blocks"]] == ["text", "display_math"]
    assert client.get("/api/book/pdf").content.startswith(b"%PDF")
    image = client.get(f"/api/blocks/{book['blocks'][1]['id']}/image")
    assert image.headers["content-type"] == "image/png" and image.content[:4] == b"\x89PNG"
    assert client.get(f"/api/blocks/{book['blocks'][0]['id']}/image").status_code == 404


def test_display_math_crop_excludes_adjacent_prose_and_page_number(tmp_path):
    pdf = tmp_path / "equation.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=595, height=842)
        red = (1, 0, 0)
        page.insert_text((72, 100), "This paragraph sets the body font size.")
        page.insert_text((249, 777), "Multiply by the weight vector:", color=red)
        page.insert_text((250, 789), "y = W x", fontname="symb")
        page.insert_text((480, 789), "(6.11)")
        page.insert_text((255, 800), "176", fontsize=9, color=red)
        doc.save(pdf)

    book = PdfParser().parse(str(pdf))
    [equation] = [block for block in book.blocks if block.kind == "display_math"]
    service = TranslationService(FakeTranslator(delay=0), MemoryCache(), Glossary([]))
    scheduler = ReadingScheduler(book, service, EventBus())
    app = create_app(book, pdf, scheduler, tmp_path / "glossary.json")
    with TestClient(app) as client:
        response = client.get(f"/api/blocks/{equation.id}/image")
    assert response.status_code == 200
    crop = pymupdf.Pixmap(response.content)
    samples = crop.samples
    assert samples[0::3] == samples[1::3]  # no red text from either neighboring line
    left, right = crop.width // 2, crop.width - 68
    for columns in (range(left), range(right, crop.width)):
        assert any(crop.pixel(x, y)[0] < 128 for y in range(crop.height) for x in columns)


def test_pdf_and_images_are_revalidated(client):
    # same URLs for every book opened on this port: a cached copy would show another book
    book = client.get("/api/book").json()
    pdf = client.get("/api/book/pdf")
    assert pdf.headers["cache-control"] == "no-cache"
    image = client.get(f"/api/blocks/{book['blocks'][1]['id']}/image")
    assert image.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("rotation", [0, 90])
def test_inline_math_crop_is_tight_and_cached(tmp_path, monkeypatch, rotation):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.set_cropbox(pymupdf.Rect(14, 18, 580, 824))
        page.insert_text((72, 100), "Let", fontsize=11)
        page.insert_text((94, 100), "W", fontname="symb", fontsize=11)
        page.insert_text((108, 100), "be the original symbol.", fontsize=11)
        page.set_rotation(rotation)
        pdf = tmp_path / "math.pdf"
        doc.save(pdf)
    book = PdfParser().parse(str(pdf))
    service = TranslationService(FakeTranslator(delay=0), MemoryCache(), Glossary([]))
    scheduler = ReadingScheduler(book, service, EventBus())
    app = create_app(book, pdf, scheduler, tmp_path / "glossary.json")
    calls = []
    render = pymupdf.Page.get_pixmap

    def counted(page, **kwargs):
        calls.append(kwargs["clip"])
        return render(page, **kwargs)

    monkeypatch.setattr(pymupdf.Page, "get_pixmap", counted)
    [block] = book.blocks
    with TestClient(app) as client:
        base = f"/api/blocks/{block.id}/math"
        image = client.get(f"{base}/1/image")
        assert image.status_code == 200
        assert image.headers["cache-control"] == "no-cache"
        assert image.headers["content-type"] == "image/png"
        pix = pymupdf.Pixmap(image.content)
        assert 10 < pix.width < 35 and 20 < pix.height < 40
        assert min(pix.samples) < 128  # the rotated crop still contains the formula
        assert client.get(f"{base}/1/image").content == image.content
        assert len(calls) == 1
        for invalid in ("0", "-1", "NaN", "1.5"):
            assert client.get(f"{base}/{invalid}/image").status_code == 422
        assert client.get(f"{base}/2/image").status_code == 404
        assert client.get("/api/blocks/unknown/math/1/image").status_code == 404
        valid = block.spans["<m1/>"]
        for invalid_source in (
            replace(valid.source, page=book.page_count),
            replace(valid.source, bbox=(0.1, 0.1, 0.1, 0.2)),
            replace(valid.source, bbox=(-0.1, 0.1, 0.3, 0.2)),
        ):
            block.spans["<m1/>"] = replace(valid, source=invalid_source)
            assert client.get(f"{base}/1/image").status_code == 422
        assert len(calls) == 1


def test_translation_uses_the_glossary(client):
    [t] = wait_translated(client, 1)
    assert t["status"] == "done" and "đồ thị tính toán" in t["text"]


def test_glossary_edit_is_validated_saved_and_requeues_affected_blocks(client):
    wait_translated(client, 1)
    assert client.put("/api/glossary", json=[{"source": "", "target": "x"}]).status_code == 422
    r = client.put(
        "/api/glossary", json=[{"source": "directed graph", "target": "đồ thị có hướng"}]
    )
    assert r.json() == {"requeued": 1}
    assert json.loads(client.user_glossary.read_text("utf-8"))[0]["target"] == "đồ thị có hướng"
    assert client.get("/api/glossary").json()["user"][0]["source"] == "directed graph"
    for _ in range(200):
        [t] = wait_translated(client, 1)
        if "đồ thị có hướng" in t["text"]:
            return
    raise AssertionError("block was not retranslated with the new term")


async def test_early_sse_disconnect_cleans_up_event_bus_subscriber(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), "Hello world.", fontsize=11)
    pdf = tmp_path / "b.pdf"
    doc.save(pdf)
    book = PdfParser().parse(str(pdf))
    bus = EventBus()
    service = TranslationService(FakeTranslator(delay=0), MemoryCache(), Glossary([]))
    scheduler = ReadingScheduler(book, service, bus)
    app = create_app(book, pdf, scheduler, tmp_path / "glossary.user.json")
    events_ep = next(r.endpoint for r in app.routes if getattr(r, "path", None) == "/api/events")
    resp = await events_ep()
    first = await anext(resp.body_iterator)
    assert first == ": connected\n\n"
    await resp.body_iterator.aclose()
    assert len(bus._subscribers) == 0


ANN_ID = "0b6f3c9e-1d2a-4c5b-9e8f-7a6b5c4d3e2f"


def ann(book_id, **kw):
    return {"book_id": book_id, "page": 0, "kind": "highlight",
            "rects": [[0.1, 0.1, 0.5, 0.12]], "quote": "computational graph", **kw}  # fmt: skip


def test_annotations_roundtrip_and_validation(client):
    book_id = client.get("/api/book").json()["id"]
    r = client.put(f"/api/annotations/{ANN_ID}", json=ann(book_id, note="xem lại"))
    assert r.status_code == 200 and r.json()["created"]
    created = r.json()["created"]
    r = client.put(f"/api/annotations/{ANN_ID}", json=ann(book_id, color="green"))
    assert r.json()["created"] == created and r.json()["color"] == "green"
    assert [a["id"] for a in client.get("/api/annotations").json()] == [ANN_ID]

    bad = [
        ann("other-book"),
        ann(book_id, page=5),
        ann(book_id, rects=[[0.5, 0.1, 0.2, 0.2]]),
        ann(book_id, rects=[]),
        ann(book_id, kind="ink"),
        ann(book_id, color="red"),
        ann(book_id, note="x" * 10_001),
        ann(book_id, block_id="nope"),
    ]
    for body in bad:
        assert client.put(f"/api/annotations/{ANN_ID}", json=body).status_code == 422, body
    assert client.put("/api/annotations/not-a-uuid", json=ann(book_id)).status_code == 422
    assert client.get("/api/annotations").json()[0]["color"] == "green"  # nothing half-saved

    assert client.delete(f"/api/annotations/{ANN_ID}").status_code == 200
    assert client.delete(f"/api/annotations/{ANN_ID}").status_code == 404


def test_reader_state(client):
    assert client.get("/api/state").json()["page"] == 0
    book_id = client.get("/api/book").json()["id"]
    assert client.put("/api/state", json={"page": 0, "scale": 1.5}).status_code == 200
    assert client.get("/api/state").json() == {"book_id": book_id, "page": 0, "scale": 1.5}
    assert client.put("/api/state", json={"page": 3}).status_code == 422
    assert client.put("/api/state", json={"scale": 99}).status_code == 422


def test_export_writes_a_copy_with_annotations(client, tmp_path):
    pdf = tmp_path / "b.pdf"
    before = pdf.read_bytes()
    book_id = client.get("/api/book").json()["id"]
    client.put(f"/api/annotations/{ANN_ID}", json=ann(book_id, note="ghi chú"))
    note_id = ANN_ID[:-1] + "0"
    client.put(f"/api/annotations/{note_id}", json=ann(book_id, kind="note", note="pin"))
    r = client.post("/api/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    out = pymupdf.open(stream=r.content, filetype="pdf")
    kinds = sorted(a.type[1] for a in out[0].annots())
    assert kinds == ["Highlight", "Text"]
    assert pdf.read_bytes() == before  # the original is never written


def test_sqlite_annotation_store_survives_reopen(tmp_path):
    from scholarflow.adapters.sqlite_annotations import SqliteAnnotationStore
    from scholarflow.core.annotations import Annotation, ReaderState

    path = tmp_path / "c.sqlite"
    s = SqliteAnnotationStore(path)
    s.put(Annotation(ANN_ID, "b", 2, "highlight", [(0.1, 0.1, 0.2, 0.2)], note="n"))
    s.put_state(ReaderState("b", 2, "page-width"))
    s2 = SqliteAnnotationStore(path)
    [a] = s2.list("b")
    assert a.rects == [(0.1, 0.1, 0.2, 0.2)] and a.note == "n" and a.created
    assert s2.get_state("b") == ReaderState("b", 2, "page-width")
    assert s2.delete("b", ANN_ID) and s2.list("b") == []


def test_ahead_takes_a_block_range_and_rejects_a_bad_one(client):
    assert client.post("/api/ahead", json={"first": 0, "last": 1}).json() == {"ahead": [0, 1]}
    assert client.post("/api/ahead", json={"first": 1, "last": 0}).status_code == 422
    assert client.post("/api/ahead", json={"first": 0, "last": 99}).status_code == 422
    assert client.post("/api/ahead", json={}).json() == {"ahead": None}  # stop


def test_focus_takes_an_inclusive_block_range_and_keeps_single_block_requests(client):
    assert client.post("/api/focus", json={"index": 0, "last": 1}).json() == {"index": 0, "last": 1}
    assert client.post("/api/focus", json={"index": None}).json() == {"index": None}
    assert client.post("/api/focus", json={"index": 1, "last": 0}).status_code == 422
    assert client.post("/api/focus", json={"index": 0, "last": 99}).status_code == 422
    assert client.post("/api/focus", json={"index": 0}).json() == {"index": 0}


def test_figure_endpoint_renders_union_with_labels_at_edges(tmp_path):
    pdf = tmp_path / "label-edges.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page(width=600, height=800)
        page.insert_text((60, 80), "This body paragraph introduces the image and its labels.")
        page.draw_rect(pymupdf.Rect(180, 160, 480, 360), fill=(0.2, 0.4, 0.8))
        page.insert_text((65, 180), "Row label", color=(1, 0, 0))
        page.insert_text((390, 400), "Bottom label", color=(1, 0, 0))
        page.insert_text((60, 440), "Figure 1: Label edges.")
        doc.save(pdf)
    book = PdfParser().parse(str(pdf))
    [figure] = [b for b in book.blocks if b.kind == "figure"]
    service = TranslationService(FakeTranslator(delay=0), MemoryCache(), Glossary([]))
    scheduler = ReadingScheduler(book, service, EventBus())
    app = create_app(book, pdf, scheduler, tmp_path / "glossary.json")
    with TestClient(app) as client:
        response = client.get(f"/api/blocks/{figure.id}/image")
    assert response.status_code == 200
    crop = pymupdf.Pixmap(response.content)

    # Both labels are outside the drawing; red ink must survive at the left and bottom.
    def red_at(x, y):
        r, g, b = crop.pixel(x, y)[:3]
        return r > 150 and g < 100 and b < 100

    assert crop.width >= 2 * (480 - 65)
    assert crop.height >= 2 * (400 - 160)
    assert any(red_at(x, y) for y in range(crop.height // 4) for x in range(140))
    assert any(
        red_at(x, y)
        for y in range(crop.height - 45, crop.height)
        for x in range(crop.width - 230, crop.width)
    )
