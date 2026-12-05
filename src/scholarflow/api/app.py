"""HTTP adapter: FastAPI app serving the reader UI, the book and translation events (docs/02 §5)."""

from __future__ import annotations

import functools
import json
import logging
import re
import webbrowser
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import pymupdf
from fastapi import Body, FastAPI, HTTPException
from fastapi import Path as PathParam
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from scholarflow.adapters.pdf_export import export_annotated
from scholarflow.adapters.sqlite_annotations import MemoryAnnotationStore
from scholarflow.config import write_atomic
from scholarflow.core.annotations import parse_annotation, parse_state
from scholarflow.core.glossary import Glossary, parse_terms
from scholarflow.core.models import BlockKind, Book, SpanKind
from scholarflow.core.ports import AnnotationStore
from scholarflow.core.scheduler import ReadingScheduler, dump_translation

if TYPE_CHECKING:
    from scholarflow.adapters.llama_server import LlamaServer

log = logging.getLogger(__name__)
STATIC = Path(__file__).resolve().parent.parent / "static"
IMAGE_CACHE = 64
CROP_MARGIN = 4
DISPLAY_MATH_CROP_MARGIN = 0  # the parser includes padding, bounded by nearby text


def create_app(
    book: Book,
    pdf_path: Path,
    scheduler: ReadingScheduler,
    user_glossary_path: Path,
    open_browser_at: str | None = None,
    managed_server: LlamaServer | None = None,
    annotations: AnnotationStore | None = None,
) -> FastAPI:
    store = annotations if annotations is not None else MemoryAnnotationStore()
    service = scheduler.service
    doc = pymupdf.open(pdf_path)
    blocks = {b.id: b for b in book.blocks}

    @functools.lru_cache(maxsize=IMAGE_CACHE)
    def crop(
        page_num: int, bbox: tuple[float, float, float, float], m: float, inline: bool
    ) -> bytes:
        page = doc[page_num]
        w, h = page.rect.width, page.rect.height
        x0, y0, x1, y1 = bbox
        clip = pymupdf.Rect(x0 * w - m, y0 * h - m, x1 * w + m, y1 * h + m) & page.rect
        if inline:
            upright = clip * page.derotation_matrix
            scale = min(2, 1600 / upright.width, 240 / upright.height)
            matrix = pymupdf.Matrix(scale, scale).prerotate(-page.rotation)
            return page.get_pixmap(clip=clip, matrix=matrix, annots=False).tobytes("png")
        return page.get_pixmap(clip=clip, dpi=144).tobytes("png")

    def crop_response(
        page: int, bbox: tuple[float, float, float, float], margin: float, inline: bool = False
    ) -> Response:
        # ids repeat across books
        return Response(crop(page, bbox, margin, inline), media_type="image/png",
                        headers={"Cache-Control": "no-cache"})  # fmt: skip

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        scheduler.start()
        if open_browser_at:
            webbrowser.open(open_browser_at)
        try:
            yield
        finally:
            await scheduler.stop()
            if close := getattr(service.translator, "aclose", None):
                await close()
            if managed_server is not None:
                managed_server.__exit__(None, None, None)

    app = FastAPI(title="ScholarFlow", lifespan=lifespan)
    # bound to 127.0.0.1; also refuse other Host names so a web page cannot DNS-rebind to us
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )

    @app.get("/api/book")
    async def get_book() -> dict:
        return {**asdict(book), "source_lang": service.source, "target_lang": service.target}

    @app.get("/api/book/pdf")
    async def get_pdf() -> FileResponse:
        # the URL is the same for every book: revalidate (ETag), or a tab shows the last book's PDF
        return FileResponse(
            pdf_path, media_type="application/pdf", headers={"Cache-Control": "no-cache"}
        )

    @app.get("/api/blocks/{block_id}/image")
    async def block_image(block_id: str) -> Response:
        block = blocks.get(block_id)
        if block is None or block.kind not in (BlockKind.DISPLAY_MATH, BlockKind.FIGURE):
            raise HTTPException(404, "no image for this block")
        margin = DISPLAY_MATH_CROP_MARGIN if block.kind is BlockKind.DISPLAY_MATH else CROP_MARGIN
        return crop_response(block.page, block.bbox, margin)

    @app.get("/api/blocks/{block_id}/math/{number}/image")
    async def math_image(block_id: str, number: Annotated[int, PathParam(ge=1)]) -> Response:
        block = blocks.get(block_id)
        span = block.spans.get(f"<m{number}/>") if block else None
        if span is None or span.kind is not SpanKind.MATH or span.source is None:
            raise HTTPException(404, "no source image for this formula")
        source = span.source
        x0, y0, x1, y1 = source.bbox
        if not (0 <= source.page < len(doc) and 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
            raise HTTPException(422, "invalid source page or bounds")
        return crop_response(source.page, source.bbox, 0.5, inline=True)

    @app.get("/api/translations")
    async def translations() -> list[dict]:
        return [dump_translation(t) for t in scheduler.results.values()]

    @app.post("/api/ahead")
    async def ahead(
        first: Annotated[int | None, Body()] = None, last: Annotated[int | None, Body()] = None
    ) -> dict:
        n = len(book.blocks)
        if first is not None and last is not None and not 0 <= first <= last < n:
            raise HTTPException(422, "first..last must be block indices in order")
        scheduler.set_ahead(first, last)
        return {"ahead": scheduler.ahead}

    @app.post("/api/focus")
    async def focus(
        index: Annotated[int | None, Body()],
        pin: Annotated[bool, Body()] = False,
        last: Annotated[int | None, Body()] = None,
    ) -> dict:
        if (index is None and pin) or (
            last is not None and (pin or index is None or not 0 <= index <= last < len(book.blocks))
        ):
            raise HTTPException(422, "index..last must be block indices in order for a viewport")
        index = scheduler.set_focus(index, pin, last=last)
        return {"index": index} if last is None else {"index": index, "last": last}

    @app.get("/api/events")
    async def events() -> StreamingResponse:
        sub = scheduler.bus.subscribe()  # before the client learns it is connected

        async def stream():
            try:
                yield ": connected\n\n"  # flush headers so EventSource opens at once
                async for event in sub:
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
            finally:
                await sub.aclose()

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache"})  # fmt: skip

    @app.get("/api/glossary")
    async def get_glossary() -> dict:
        g = service.glossary
        return {"seed": [asdict(t) for t in g.seed], "user": [asdict(t) for t in g.user]}

    @app.put("/api/glossary")
    async def put_glossary(raw: Annotated[list[dict], Body()]) -> dict:
        try:
            user = parse_terms(raw)
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, str(exc)) from exc
        old = service.glossary
        new = Glossary(old.seed, user)
        changed = [
            b.index
            for b in book.blocks
            if b.kind.translatable
            and old.fingerprint(old.match(b.text)) != new.fingerprint(new.match(b.text))
        ]
        write_atomic(
            user_glossary_path, json.dumps([asdict(t) for t in user], ensure_ascii=False, indent=1)
        )
        service.glossary = new
        scheduler.requeue(changed)
        return {"requeued": len(changed)}

    @app.get("/api/annotations")
    async def list_annotations() -> list[dict]:
        return [asdict(a) for a in store.list(book.id)]

    @app.put("/api/annotations/{ann_id}")
    async def put_annotation(ann_id: str, raw: Annotated[dict, Body()]) -> dict:
        try:
            ann = parse_annotation(raw, book, ann_id)
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, str(exc)) from exc
        return asdict(store.put(ann))

    @app.delete("/api/annotations/{ann_id}")
    async def delete_annotation(ann_id: str) -> dict:
        if not store.delete(book.id, ann_id):
            raise HTTPException(404, "no such annotation")
        return {"deleted": ann_id}

    @app.get("/api/state")
    async def get_state() -> dict:
        state = store.get_state(book.id)
        return asdict(state) if state else {"book_id": book.id, "page": 0, "scale": "auto"}

    @app.put("/api/state")
    async def put_state(raw: Annotated[dict, Body()]) -> dict:
        try:
            state = parse_state(raw, book)
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, str(exc)) from exc
        store.put_state(state)
        return asdict(state)

    @app.post("/api/export")
    async def export() -> Response:
        data = export_annotated(pdf_path, store.list(book.id))
        # headers are latin-1: keep the download name ASCII
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", pdf_path.stem) + ".annotated.pdf"
        return Response(data, media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})  # fmt: skip

    if (STATIC / "index.html").exists():
        app.mount("/", StaticFiles(directory=STATIC, html=True), name="ui")
    else:

        @app.get("/", response_class=HTMLResponse)
        async def no_ui() -> str:
            return "<p>Reader UI is not built: run <code>make build</code>.</p>"

    return app
