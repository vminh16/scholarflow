import sys
from pathlib import Path

import httpx
import pymupdf
import pytest
from fastapi.testclient import TestClient

from scholarflow.adapters.llm_fake import FakeTranslator
from scholarflow.adapters.pdf_parser import PdfParser
from scholarflow.adapters.sqlite_cache import MemoryCache
from scholarflow.api.app import create_app
from scholarflow.cli import _probe_endpoint, ensure_local_server
from scholarflow.config import Settings, available_ram_mb, require_ram_mb
from scholarflow.core.events import EventBus
from scholarflow.core.glossary import Glossary
from scholarflow.core.pipeline import TranslationService
from scholarflow.core.scheduler import ReadingScheduler


def test_require_ram_mb_raises_when_insufficient_memory(monkeypatch):
    import scholarflow.config as config_mod

    monkeypatch.setattr(config_mod, "available_ram_mb", lambda: 1200)
    with pytest.raises(RuntimeError, match=r"1200 MiB < 3500 MiB"):
        require_ram_mb(3500)


def test_require_ram_mb_passes_when_sufficient_memory(monkeypatch):
    import scholarflow.config as config_mod

    monkeypatch.setattr(config_mod, "available_ram_mb", lambda: 5000)
    assert require_ram_mb(3500) == 5000


@pytest.mark.skipif(
    sys.platform == "win32", reason="Linux /proc/meminfo; Windows uses GlobalMemoryStatusEx"
)
def test_available_ram_mb_reads_proc_meminfo(monkeypatch, tmp_path):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal:       16384000 kB\nMemAvailable:    8192000 kB\n")
    monkeypatch.setattr(
        "scholarflow.config.Path", lambda p: meminfo if str(p) == "/proc/meminfo" else Path(p)
    )
    assert available_ram_mb() == 8000


def test_probe_endpoint_health_or_models(monkeypatch):
    calls = []

    class DummyResponse:
        def __init__(self, status_code):
            self.status_code = status_code

    def fake_get(url, timeout=0.8):
        calls.append(url)
        if url.endswith("/health"):
            return DummyResponse(200)
        return DummyResponse(404)

    monkeypatch.setattr("httpx.get", fake_get)
    assert _probe_endpoint("http://127.0.0.1:8080/v1") is True
    assert "http://127.0.0.1:8080/health" in calls


def test_probe_endpoint_fails_when_unreachable(monkeypatch):
    def fake_get(url, timeout=0.8):
        raise RuntimeError("connection refused")

    monkeypatch.setattr("httpx.get", fake_get)
    assert _probe_endpoint("http://127.0.0.1:8080/v1") is False


@pytest.mark.parametrize("loaded", ["qwen", "qwen.gguf", "/models/qwen.gguf"])
def test_ensure_local_server_reuses_matching_model(monkeypatch, loaded):
    calls = []

    def get(url, timeout):
        calls.append((url, timeout))
        if url.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": loaded}]})
        return httpx.Response(404)

    monkeypatch.setattr("httpx.get", get)
    assert ensure_local_server(Settings(llm_model="qwen")) is None
    assert any(url.endswith("/v1/models") for url, _ in calls)
    assert all(timeout <= 0.8 for _, timeout in calls)


@pytest.mark.parametrize(
    "models, props, expected, accepted",
    [
        ({"data": [{"id": "other.gguf"}]}, None, "qwen", False),
        ({"data": [{"id": "alias"}]}, {"model_path": "/models/qwen.gguf"}, "qwen", True),
        ({"data": [{"id": "qwen"}]}, {"model_path": "/models/other.gguf"}, "qwen", False),
        ({"data": []}, None, "qwen", False),
        ({"hello": "world"}, None, "qwen", False),
        (None, None, "qwen", False),
        ({"data": [{"id": "qwen-large.gguf"}]}, None, "qwen", False),
    ],
)
def test_existing_local_server_identity(monkeypatch, models, props, expected, accepted):
    def get(url, timeout):
        if url.endswith("/health"):
            return httpx.Response(404)  # even a non-LLM listener must not trigger auto-start
        if url.endswith("/models") and models is not None:
            return httpx.Response(200, json=models)
        if url.endswith("/props") and props is not None:
            return httpx.Response(200, json=props)
        return httpx.Response(200, text="<html>another service</html>")

    monkeypatch.setattr("httpx.get", get)
    monkeypatch.setattr("shutil.which", lambda _: pytest.fail("must not start another server"))
    settings = Settings(llm_model=expected)
    if accepted:
        assert ensure_local_server(settings) is None
    else:
        with pytest.raises(SystemExit) as error:
            ensure_local_server(settings)
        message = str(error.value)
        assert "8080" in message and "qwen" in message
        assert "stop" in message.lower() and "SCHOLARFLOW_LLM_MODEL" in message
        if models and models.get("data"):
            assert "other.gguf" in message or "qwen-large.gguf" in message


def test_ensure_local_server_noop_if_not_localhost(monkeypatch):
    s = Settings(llm_base_url="https://api.openai.com/v1")
    monkeypatch.setattr("scholarflow.cli._probe_endpoint", lambda url: False)
    server = ensure_local_server(s)
    assert server is None


def test_ensure_local_server_noop_if_auto_start_false(monkeypatch):
    s = Settings()
    monkeypatch.setattr("scholarflow.cli._probe_endpoint", lambda url: False)
    server = ensure_local_server(s, auto_start=False)
    assert server is None


def test_ensure_local_server_warns_and_aborts_if_ram_low(monkeypatch, tmp_path):
    model = tmp_path / "small.gguf"
    with model.open("wb") as f:
        f.truncate(530 * 1024 * 1024)
    s = Settings(model_dir=tmp_path, llm_model="small")
    monkeypatch.setattr("shutil.which", lambda binary: "/usr/bin/llama-server")
    monkeypatch.setattr("scholarflow.cli._probe_endpoint", lambda url: False)
    monkeypatch.setattr("scholarflow.config.available_ram_mb", lambda: 1500)
    with pytest.raises(
        SystemExit, match=r"Insufficient available RAM \(1500 MiB < 1554 MiB required"
    ):
        ensure_local_server(s)


def test_ensure_local_server_aborts_if_binary_missing(monkeypatch):
    s = Settings()
    monkeypatch.setattr("scholarflow.cli._probe_endpoint", lambda url: False)
    monkeypatch.setattr("scholarflow.config.available_ram_mb", lambda: 8000)
    monkeypatch.setattr("shutil.which", lambda binary: None)
    with pytest.raises(SystemExit, match=r"llama-server binary not found in PATH"):
        ensure_local_server(s)


def test_ensure_local_server_aborts_if_no_gguf_models(monkeypatch, tmp_path):
    s = Settings(model_dir=tmp_path / "models")
    (tmp_path / "models").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("scholarflow.cli._probe_endpoint", lambda url: False)
    monkeypatch.setattr("scholarflow.config.available_ram_mb", lambda: 8000)
    monkeypatch.setattr("shutil.which", lambda binary: "/usr/bin/llama-server")
    with pytest.raises(SystemExit, match=r"No GGUF models found"):
        ensure_local_server(s)


def test_ensure_local_server_starts_server_successfully(monkeypatch, tmp_path):
    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    (models_dir / "qwen.gguf").write_text("dummy")
    s = Settings(model_dir=models_dir, llm_model="qwen")
    monkeypatch.setattr("scholarflow.cli._probe_endpoint", lambda url: False)
    monkeypatch.setattr("scholarflow.config.available_ram_mb", lambda: 8000)
    monkeypatch.setattr("shutil.which", lambda binary: "/usr/bin/llama-server")

    mock_started = False

    class MockLlamaServer:
        def __init__(self, binary, model, port, threads, **kw):
            self.binary = binary
            self.model = model
            self.port = port
            self.threads = threads

        def __enter__(self):
            nonlocal mock_started
            mock_started = True
            return self

        def __exit__(self, *a):
            pass

    monkeypatch.setattr("scholarflow.cli.LlamaServer", MockLlamaServer)
    server = ensure_local_server(s)
    assert server is not None
    assert mock_started is True
    assert server.model == models_dir / "qwen.gguf"


def test_create_app_shuts_down_managed_server_on_lifespan_exit(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), "Hello world", fontsize=11)
    pdf = tmp_path / "doc.pdf"
    doc.save(pdf)
    book = PdfParser().parse(str(pdf))
    service = TranslationService(FakeTranslator(), MemoryCache(), Glossary([]))
    scheduler = ReadingScheduler(book, service, EventBus())

    exited = False

    class MockServer:
        def __exit__(self, *args):
            nonlocal exited
            exited = True

    server = MockServer()
    app = create_app(
        book,
        pdf,
        scheduler,
        tmp_path / "glossary.user.json",
        managed_server=server,
    )
    with TestClient(app):
        assert not exited
    assert exited is True


@pytest.mark.parametrize("override", [None, "custom", "custom.gguf"])
def test_local_model_selection_and_size_based_ram(monkeypatch, tmp_path, override):
    monkeypatch.delenv("SCHOLARFLOW_LLM_MODEL", raising=False)
    reference = "scholarflow-qwen3.5-0.8b-sft-v2-Q4_K_M"
    for name in ("Hunyuan-MT-7B", reference, "custom"):
        with (tmp_path / f"{name}.gguf").open("wb") as f:
            f.truncate(530 * 1024 * 1024)
    monkeypatch.setattr("scholarflow.cli._probe_endpoint", lambda url: False)
    monkeypatch.setattr("scholarflow.config.available_ram_mb", lambda: 1600)
    monkeypatch.setattr("shutil.which", lambda binary: "/usr/bin/llama-server")
    monkeypatch.setattr("scholarflow.cli.LlamaServer.__enter__", lambda self: self)
    if override:
        monkeypatch.setenv("SCHOLARFLOW_LLM_MODEL", override)
    server = ensure_local_server(Settings(model_dir=tmp_path))
    assert Path(server.cmd[2]).stem == ("custom" if override else reference)
    assert server.min_ram_mb == 1554


def test_missing_named_model_lists_files_without_starting_another(monkeypatch, tmp_path):
    (tmp_path / "Hunyuan-MT-7B.gguf").touch()
    monkeypatch.setattr("scholarflow.cli._probe_endpoint", lambda url: False)
    monkeypatch.setattr("shutil.which", lambda binary: "/usr/bin/llama-server")
    monkeypatch.setattr("scholarflow.cli.LlamaServer.__enter__", lambda self: self)
    with pytest.raises(SystemExit, match="missing-model.*Hunyuan-MT-7B.gguf"):
        ensure_local_server(Settings(model_dir=tmp_path, llm_model="missing-model"))
