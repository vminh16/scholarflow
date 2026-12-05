"""HTTP entry for desktop mode.

/api/desktop/*   home screen: setup state, start engine, open/close a book
/api/*           the open book's reader routes (api.app.create_app), 409 when none is open
/*               the built React UI, which shows Home or the reader from /api/desktop/state
"""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from scholarflow.api.app import STATIC
from scholarflow.desktop.runtime import Phase, Runtime


class StartBody(BaseModel):
    allow_gpu: bool | None = None  # None: keep the saved choice


class OpenBody(BaseModel):
    path: str


def create_desktop_app(runtime: Runtime) -> ASGIApp:
    tasks: set[asyncio.Task] = set()

    def spawn(coro) -> None:  # keep a reference: the loop holds tasks only weakly
        task = asyncio.create_task(coro)
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            await runtime.shutdown()

    shell = FastAPI(title="ScholarFlow desktop", lifespan=lifespan)
    shell.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )

    @shell.get("/api/desktop/state")
    async def state() -> dict:
        return runtime.state()

    @shell.post("/api/desktop/start", status_code=202)
    async def start(body: StartBody) -> dict:
        spawn(runtime.start_engine(body.allow_gpu))
        await asyncio.sleep(0)  # let the phase change before the UI polls again
        return runtime.state()

    @shell.post("/api/desktop/open", status_code=202)
    async def open_book(body: OpenBody) -> dict:
        path = Path(body.path).expanduser()
        if not path.is_file() or path.suffix.lower() != ".pdf":
            raise HTTPException(400, f"Không phải file PDF: {path}")
        if runtime.phase not in (Phase.READY, Phase.READING):
            raise HTTPException(409, "Bộ dịch chưa sẵn sàng")
        spawn(runtime.open_book(path))
        await asyncio.sleep(0)
        return runtime.state()

    @shell.post("/api/desktop/close")
    async def close_book() -> dict:
        await runtime.close_book()
        return runtime.state()

    if (STATIC / "index.html").exists():
        shell.mount("/", StaticFiles(directory=STATIC, html=True), name="ui")

    no_book = JSONResponse({"detail": "no book is open"}, status_code=409)

    async def dispatch(scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if (
            scope["type"] == "http"
            and path.startswith("/api/")
            and not path.startswith("/api/desktop")
        ):
            reader = runtime.reader
            await (reader.app if reader else no_book)(scope, receive, send)
            return
        await shell(scope, receive, send)

    return dispatch
