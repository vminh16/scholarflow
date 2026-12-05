"""Desktop state machine: first-run setup, the translation engine and the open book.

    SETUP ──start_engine──> DOWNLOADING ──> STARTING ──> READY ──open_book──> OPENING ──> READING
                                    │             │                               │
                                    └─────────────┴──────> ERROR <────────────────┘
    READING ──close_book──> READY;  ERROR ──start_engine──> retry

Blocking work (download, llama-server start, PDF parsing) runs in worker threads; the HTTP layer
only reads `state()` and calls the async methods here. One instance per process.
"""

import asyncio
import json
import logging
import os
import shutil
import socket
import sys
import time
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path

import httpx

from scholarflow.adapters.llama_server import LlamaServer
from scholarflow.adapters.sqlite_annotations import SqliteAnnotationStore
from scholarflow.api.app import create_app
from scholarflow.cli import build_scheduler, load_book
from scholarflow.config import Settings, available_ram_mb, total_ram_mb, write_atomic
from scholarflow.core.scheduler import ReadingScheduler
from scholarflow.desktop import gpu
from scholarflow.desktop.catalog import DEFAULT_MODEL, ModelSpec
from scholarflow.desktop.download import download

log = logging.getLogger("scholarflow.desktop")
EXE = ".exe" if sys.platform == "win32" else ""
RECENT_MAX = 12


class Phase(StrEnum):
    SETUP = "setup"  # waiting for the user's GPU choice and "start"
    DOWNLOADING = "downloading"
    STARTING = "starting"  # llama-server is loading the model
    READY = "ready"  # engine up, no book open
    OPENING = "opening"  # parsing a PDF
    READING = "reading"
    ERROR = "error"


@dataclass(slots=True)
class Prefs:
    """Saved choices, in <data_dir>/desktop.json."""

    gpu_consent: bool | None = None  # None: not asked yet
    recent: list[dict] = field(default_factory=list)  # [{path, title, opened}], newest first


@dataclass(slots=True)
class Reader:
    """The open book: the reader HTTP app and what must be stopped when it closes."""

    path: Path
    title: str
    app: object  # ASGI app from api.app.create_app
    scheduler: ReadingScheduler


def warm_up(base_url: str) -> None:
    try:
        httpx.post(
            f"{base_url}/v1/chat/completions",
            json={"messages": [{"role": "user", "content": "Hi"}], "max_tokens": 4},
            timeout=120,
        )
    except httpx.HTTPError:
        log.warning("engine warm-up failed; the first paragraph will be slower")


def cpu_threads() -> int:
    """llama.cpp threads: about two thirds of the physical cores (assumed logical / 2).

    Measured on an i5-11400H (6 cores): 4 threads 23-25 tok/s steady; 6 threads 12-22 tok/s,
    because the reader UI (WebKit) competes for the same cores and the app feels laggy."""
    return max(2, (os.cpu_count() or 4) // 3)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Runtime:
    def __init__(
        self,
        settings: Settings,
        llama_dir: Path | None,
        model: ModelSpec = DEFAULT_MODEL,
        backend: str = "openai-compat",  # "fake" skips the engine: UI tests and development
    ):
        self.settings = settings
        self.llama_dir = llama_dir
        self.model = model
        self.backend = backend
        self.prefs_path = settings.data_dir / "desktop.json"
        self.prefs = self._load_prefs()
        self.phase = Phase.SETUP
        self.message = ""  # human-readable detail for the current phase or error
        self.progress: tuple[int, int] | None = None  # download bytes (done, total)
        self.gpus: list[gpu.Gpu] = []
        self.device = "cpu"  # or the GPU id llama-server runs on
        self.reader: Reader | None = None
        self._server: LlamaServer | None = None
        self._closing = False

    # ---------- state for the UI ----------

    def state(self) -> dict:
        return {
            "phase": self.phase.value,
            "message": self.message,
            "progress": self.progress,
            "gpu_consent": self.prefs.gpu_consent,
            "gpus": [asdict(g) for g in self.gpus],
            "device": self.device,
            "model": {
                "name": self.model.name,
                "label": self.model.label,
                "size": self.model.size,
                "present": self._model_path().exists(),
            },
            "ram_mb": available_ram_mb(),
            "recent": [r for r in self.prefs.recent if Path(r["path"]).is_file()],
            "book": self.reader.title if self.reader else None,
        }

    # ---------- engine ----------

    async def start_engine(self, allow_gpu: bool | None = None) -> None:
        """Download the model if needed, then start llama-server. Safe to call again after ERROR.

        From READY (home screen, no book open) a new allow_gpu switches engines: the running
        llama-server is stopped and the engine restarts with the new choice."""
        switching = self.phase == Phase.READY and allow_gpu is not None
        if self.phase not in (Phase.SETUP, Phase.ERROR) and not switching:
            return
        if switching and self._server is not None:
            self.phase, self.message = Phase.STARTING, ""
            await asyncio.to_thread(self._server.__exit__, None, None, None)
            self._server = None
        if allow_gpu is not None:
            self.prefs.gpu_consent = allow_gpu
            self._save_prefs()
        if self.backend == "fake":
            self.phase = Phase.READY
            return
        try:
            if not self._model_path().exists():
                self.phase, self.message = Phase.DOWNLOADING, self.model.label
                await asyncio.to_thread(
                    download, self.model.url, self._model_path(), self.model.sha256,
                    self.model.size, self._on_progress, lambda: self._closing,
                )  # fmt: skip
                self.progress = None
            self.phase, self.message = Phase.STARTING, ""
            binary, extra = await asyncio.to_thread(self._choose_engine)
            port = free_port()
            server = LlamaServer(
                binary=binary,
                model=self._model_path(),
                port=port,
                threads=cpu_threads(),
                min_ram_mb=self.model.size // 2**20 + 1024,
                extra_args=extra,
            )
            self._server = await asyncio.to_thread(server.__enter__)
            if self.device != "cpu":
                # Vulkan compiles its shaders on the first request (~13 s on an RTX 2050):
                # pay that here, behind "starting", instead of on the reader's first paragraph
                await asyncio.to_thread(warm_up, server.url)
            self.settings.llm_base_url = f"http://127.0.0.1:{port}/v1"
            self.settings.llm_model = self.model.name
            no_gpu = self.prefs.gpu_consent and self.device == "cpu"
            self.phase = Phase.READY
            self.message = "Không tìm thấy GPU rời đủ bộ nhớ trống, đang dùng CPU." if no_gpu else ""
            log.info("engine ready on %s (%s)", self.device, binary)
        except Exception as exc:  # shown to the user; the log keeps the traceback
            log.exception("engine start failed")
            self.phase, self.message, self.progress = Phase.ERROR, str(exc)[-600:], None

    def _choose_engine(self) -> tuple[Path, tuple[str, ...]]:
        """GPU build when the user allowed a scan and a GPU has room for the model, else CPU."""
        self.device = "cpu"
        if self.prefs.gpu_consent:
            vulkan = self._binary("vulkan")
            self.gpus = gpu.list_gpus(vulkan) if vulkan else []
            chosen = gpu.pick_gpu(self.gpus, self.model.size, total_ram_mb())
            if vulkan and chosen:
                self.device = chosen.id
                return vulkan, ("--device", chosen.id, "-ngl", "99")
        cpu = self._binary("cpu")
        if cpu is None:
            raise RuntimeError("llama-server is missing from the installation")
        return cpu, ()

    def _binary(self, flavour: str) -> Path | None:
        """Bundled <llama_dir>/<flavour>/llama-server; in development, llama-server from PATH."""
        if self.llama_dir:
            path = self.llama_dir / flavour / f"llama-server{EXE}"
            return path if path.is_file() else None
        found = shutil.which("llama-server")
        return Path(found) if found and flavour == "cpu" else None

    def _model_path(self) -> Path:
        return self.settings.model_dir / self.model.filename

    def _on_progress(self, done: int, total: int) -> None:
        self.progress = (done, total)

    # ---------- books ----------

    async def open_book(self, path: Path) -> None:
        if self.phase not in (Phase.READY, Phase.READING):
            raise RuntimeError(f"cannot open a book while {self.phase.value}")
        if not path.is_file() or path.suffix.lower() != ".pdf":
            raise ValueError(f"not a PDF file: {path}")
        await self.close_book()
        self.phase, self.message = Phase.OPENING, path.name
        try:
            book = await asyncio.to_thread(load_book, path, self.settings.data_dir)
            scheduler, user_path = build_scheduler(book, self.settings, self.backend)
            app = create_app(
                book, path, scheduler, user_path,
                annotations=SqliteAnnotationStore(self.settings.data_dir / "cache.sqlite"),
            )  # fmt: skip
            scheduler.start()  # create_app's lifespan does not run for a dispatched sub-app
            self.reader = Reader(path, book.title or path.stem, app, scheduler)
            self._remember(path, self.reader.title)
            self.phase, self.message = Phase.READING, ""
        except Exception as exc:
            log.exception("opening %s failed", path)
            self.phase, self.message = Phase.READY, f"Không mở được {path.name}: {exc}"[:600]

    async def close_book(self) -> None:
        reader, self.reader = self.reader, None
        if reader is None:
            return
        await reader.scheduler.stop()
        if close := getattr(reader.scheduler.service.translator, "aclose", None):
            await close()
        if self.phase == Phase.READING:
            self.phase = Phase.READY

    async def shutdown(self) -> None:
        self._closing = True  # stops a running download
        await self.close_book()
        if self._server is not None:
            await asyncio.to_thread(self._server.__exit__, None, None, None)
            self._server = None

    # ---------- prefs ----------

    def _remember(self, path: Path, title: str) -> None:
        entry = {"path": str(path.resolve()), "title": title, "opened": int(time.time())}
        rest = [r for r in self.prefs.recent if r["path"] != entry["path"]]
        self.prefs.recent = [entry, *rest][:RECENT_MAX]
        self._save_prefs()

    def _load_prefs(self) -> Prefs:
        try:
            raw = json.loads(self.prefs_path.read_text("utf-8"))
            return Prefs(raw.get("gpu_consent"), list(raw.get("recent", [])))
        except (OSError, ValueError, AttributeError):
            return Prefs()

    def _save_prefs(self) -> None:
        write_atomic(self.prefs_path, json.dumps(asdict(self.prefs), ensure_ascii=False, indent=1))
