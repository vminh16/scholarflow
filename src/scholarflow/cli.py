"""Command line entry point and composition root: `scholarflow open book.pdf`.

Settings -> PdfParser (cached per file hash) -> Glossary (seed + user) -> SqliteCache ->
Translator (openai-compat or fake) -> TranslationService -> ReadingScheduler + EventBus ->
api.app.create_app -> uvicorn, then open the browser.
"""

import argparse
import hashlib
import json
import logging
import os
import shutil
import time
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlparse

import httpx
import uvicorn

from scholarflow.adapters.llama_server import LlamaServer
from scholarflow.adapters.llm_fake import FakeTranslator
from scholarflow.adapters.llm_openai import OpenAICompatTranslator
from scholarflow.adapters.pdf_parser import PARSER_VERSION, PdfParser
from scholarflow.adapters.sqlite_annotations import SqliteAnnotationStore
from scholarflow.adapters.sqlite_cache import SqliteCache
from scholarflow.api.app import create_app
from scholarflow.config import Settings, require_ram_mb, write_atomic
from scholarflow.core import langs
from scholarflow.core.events import EventBus
from scholarflow.core.glossary import Glossary, parse_terms
from scholarflow.core.models import Book, book_from_dict
from scholarflow.core.pipeline import TranslationService
from scholarflow.core.scheduler import ReadingScheduler

log = logging.getLogger("scholarflow")
SEED_GLOSSARY = Path(__file__).parent / "data" / "glossary_seed.json"


def load_book(pdf: Path, data_dir: Path) -> Book:
    """Parse once per file content and parser version; a big book takes ~20 s to parse."""
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    cached = data_dir / "books" / f"{digest}-p{PARSER_VERSION}.json"
    if cached.exists():
        try:
            return book_from_dict(json.loads(cached.read_text("utf-8")))
        except (ValueError, KeyError, TypeError):
            log.warning("parsed-book cache is damaged, parsing again")
    t = time.perf_counter()
    book = PdfParser().parse(str(pdf))
    log.info("parsed %s in %.1f s", pdf.name, time.perf_counter() - t)
    write_atomic(cached, json.dumps(asdict(book), ensure_ascii=False))
    return book


def build_scheduler(book: Book, s: Settings, backend: str) -> tuple[ReadingScheduler, Path]:
    """Glossary + cache + translator for one book; returns the scheduler and the user glossary path."""
    pair = (s.source_lang, s.target_lang)
    # the seed and the original user file are en->vi; other pairs get their own user file
    user_path = s.data_dir / (
        "glossary.user.json" if pair == ("en", "vi") else f"glossary.user.{pair[0]}-{pair[1]}.json"
    )
    seed = parse_terms(json.loads(SEED_GLOSSARY.read_text("utf-8"))) if pair == ("en", "vi") else []
    user = parse_terms(json.loads(user_path.read_text("utf-8"))) if user_path.exists() else []
    translator = (
        FakeTranslator()
        if backend == "fake"
        else OpenAICompatTranslator(s.llm_base_url, s.llm_model, s.llm_api_key)
    )
    service = TranslationService(
        translator,
        SqliteCache(s.data_dir / "cache.sqlite"),
        Glossary(seed, user),
        s.max_retries,
        *pair,
    )
    return ReadingScheduler(book, service, EventBus(), s.workers, s.prefetch_pages), user_path


def _probe_endpoint(base_url: str, timeout: float = 0.8) -> bool:
    """Detect an HTTP listener, including one that cannot serve LLM requests."""
    cleaned = base_url.rstrip("/")
    if cleaned.endswith("/v1"):
        health_url = f"{cleaned[:-3]}/health"
        models_url = f"{cleaned}/models"
    else:
        health_url = f"{cleaned}/health"
        models_url = f"{cleaned}/models"
    for url in (health_url, models_url):
        try:
            httpx.get(url, timeout=timeout)
            return True
        except (httpx.ReadTimeout, httpx.RemoteProtocolError):
            return True  # a listener answered/accepted: do not start over it
        except Exception:
            pass
    return False


def _verify_local_model(settings: Settings) -> None:
    """Check advertised IDs and prefer llama.cpp's actual GGUF path over its alias."""
    base = settings.llm_base_url.rstrip("/")
    root = base[:-3] if base.endswith("/v1") else base
    headers = {"Authorization": f"Bearer {settings.llm_api_key}"} if settings.llm_api_key else {}

    def get_json(url):
        try:
            response = httpx.get(url, timeout=0.8, **({"headers": headers} if headers else {}))
            return response.json() if response.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            return None

    models = get_json(f"{base}/models")
    data = models.get("data") if isinstance(models, dict) else None
    ids = (
        [m["id"] for m in data if isinstance(m, dict) and isinstance(m.get("id"), str)]
        if isinstance(data, list)
        else []
    )
    props = get_json(f"{root}/props")
    path = props.get("model_path") if isinstance(props, dict) else None
    loaded = [path] if isinstance(path, str) and path else ids

    def model_name(name):
        return Path(name).name.removesuffix(".gguf")

    if ids and any(model_name(name) == model_name(settings.llm_model) for name in loaded):
        return
    detail = ", ".join(loaded) or "unknown (no valid OpenAI-compatible /v1/models response)"
    raise SystemExit(
        f"Server at {settings.llm_base_url} reports loaded model: {detail}; "
        f"configured model: {settings.llm_model!r}. "
        "Stop the existing server (Ctrl-C in its terminal, or find its PID with "
        f"`lsof -i :{urlparse(base).port or 8080}` and run `kill <PID>`) and restart ScholarFlow, "
        "or set SCHOLARFLOW_LLM_MODEL / --model to the loaded model on an OpenAI-compatible server."
    )


def ensure_local_server(settings: Settings, auto_start: bool = True) -> LlamaServer | None:

    parsed = urlparse(settings.llm_base_url)
    is_localhost = parsed.hostname in ("127.0.0.1", "localhost", "::1")
    if not is_localhost:
        return None

    if _probe_endpoint(settings.llm_base_url):
        _verify_local_model(settings)
        return None

    if not auto_start:
        return None

    binary = shutil.which("llama-server")
    if not binary:
        raise SystemExit(
            "llama-server binary not found in PATH. Please install llama.cpp or start your LLM server manually."
        )

    model_dir = Path(settings.model_dir)
    gguf_files = sorted(model_dir.glob("*.gguf")) if model_dir.is_dir() else []
    if not gguf_files:
        raise SystemExit(
            f"No GGUF models found in {settings.model_dir}. Please place your model GGUF file there."
        )

    model_file = next(
        (m for m in gguf_files if m.name == settings.llm_model or m.stem == settings.llm_model),
        None,
    )
    if model_file is None:
        available = ", ".join(m.name for m in gguf_files)
        raise SystemExit(
            f"Model {settings.llm_model!r} not found in {model_dir}. Available GGUF files: {available}"
        )
    # Weights plus room for context, hybrid state and server buffers; round up to MiB.
    min_ram_mb = (model_file.stat().st_size + 1024**2 - 1) // 1024**2 + 1024
    try:
        require_ram_mb(min_ram_mb)
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    port = parsed.port or 8080
    threads = max(1, (os.cpu_count() or 4) // 2)
    log.info("Starting local llama-server on port %d with model %s", port, model_file.name)
    server = LlamaServer(
        binary=Path(binary),
        model=model_file,
        port=port,
        threads=threads,
        min_ram_mb=min_ram_mb,
    )
    server.__enter__()
    return server


def main() -> None:
    parser = argparse.ArgumentParser(prog="scholarflow")
    sub = parser.add_subparsers(dest="command", required=True)
    o = sub.add_parser("open", help="open a PDF in the local reader")
    o.add_argument("pdf", type=Path)
    o.add_argument("--backend", choices=["openai-compat", "fake"], default="openai-compat")
    o.add_argument("--model", help="model name sent to the endpoint (env SCHOLARFLOW_LLM_MODEL)")
    o.add_argument("--base-url", help="OpenAI-compatible endpoint (env SCHOLARFLOW_LLM_BASE_URL)")
    o.add_argument(
        "--source", help="language of the book, e.g. en, fr, zh (env SCHOLARFLOW_SOURCE_LANG)"
    )
    o.add_argument("--target", help="translate into, e.g. vi, en, ja (env SCHOLARFLOW_TARGET_LANG)")
    o.add_argument("--port", type=int, default=8765)
    o.add_argument("--no-browser", action="store_true")
    d = sub.add_parser("desktop", help="backend of the desktop app (started by the Tauri shell)")
    d.add_argument("--port", type=int, default=0, help="0 picks a free port")
    d.add_argument("--llama-dir", type=Path, help="bundled llama.cpp builds: <dir>/{cpu,vulkan}")
    d.add_argument("--backend", choices=["openai-compat", "fake"], default="openai-compat")
    d.add_argument(
        "--watch-stdin", action="store_true", help="exit when stdin closes (parent died)"
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.command == "desktop":
        return run_desktop(args)

    if not args.pdf.is_file():
        raise SystemExit(f"not a file: {args.pdf}")
    s = Settings()
    s.llm_model = args.model or s.llm_model
    s.llm_base_url = args.base_url or s.llm_base_url
    s.source_lang = args.source or s.source_lang
    s.target_lang = args.target or s.target_lang
    try:
        langs.validate(s.source_lang, s.target_lang)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    book = load_book(args.pdf, s.data_dir)
    scheduler, user_path = build_scheduler(book, s, args.backend)
    url = f"http://127.0.0.1:{args.port}"
    log.info("%s: %d pages, %d blocks, %d already translated -> %s",
             book.title, book.page_count, len(book.blocks), len(scheduler.results), url)  # fmt: skip
    if args.backend == "openai-compat":
        log.info("translating with %s at %s", s.llm_model, s.llm_base_url)

    managed_server = None
    if args.backend == "openai-compat":
        managed_server = ensure_local_server(s)

    app = create_app(
        book,
        args.pdf,
        scheduler,
        user_path,
        None if args.no_browser else url,
        managed_server=managed_server,
        annotations=SqliteAnnotationStore(s.data_dir / "cache.sqlite"),
    )
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=args.port,
        log_level="warning",
        timeout_graceful_shutdown=1,
    )  # fmt: skip  # open SSE streams never end by themselves


def run_desktop(args: argparse.Namespace) -> None:
    """Serve the desktop backend; print `READY <url>` once listening (the Tauri shell waits for it)."""
    import asyncio
    import sys
    import threading

    from scholarflow.desktop.app import create_desktop_app
    from scholarflow.desktop.runtime import Runtime, free_port

    port = args.port or free_port()
    runtime = Runtime(Settings(), args.llama_dir, backend=args.backend)
    server = uvicorn.Server(
        uvicorn.Config(
            create_desktop_app(runtime), host="127.0.0.1", port=port,
            log_level="warning", timeout_graceful_shutdown=1,
        )
    )  # fmt: skip

    if args.watch_stdin:  # the window owns us: when it goes away, so do we (and llama-server)

        def wait_for_parent() -> None:
            sys.stdin.read()
            server.should_exit = True

        threading.Thread(target=wait_for_parent, daemon=True).start()

    async def serve() -> None:
        task = asyncio.create_task(server.serve())
        while not server.started and not task.done():
            await asyncio.sleep(0.05)
        if server.started:
            print(f"READY http://127.0.0.1:{port}", flush=True)
        await task

    asyncio.run(serve())
