"""Desktop backend: download, GPU choice, and the setup -> reading flow (fake translator)."""

import asyncio
import hashlib

import httpx
import pymupdf
import pytest

from scholarflow.config import Settings
from scholarflow.desktop import gpu
from scholarflow.desktop.app import create_desktop_app
from scholarflow.desktop.catalog import DEFAULT_MODEL, ModelSpec
from scholarflow.desktop.download import DownloadError, download
from scholarflow.desktop.runtime import Phase, Runtime

BLOB = bytes(range(256)) * 4096  # 1 MiB
SHA = hashlib.sha256(BLOB).hexdigest()


def ranged_server(calls: list[str]) -> httpx.Client:
    def handle(request: httpx.Request) -> httpx.Response:
        rng = request.headers.get("range")
        calls.append(rng or "")
        if rng:
            start = int(rng.removeprefix("bytes=").rstrip("-"))
            return httpx.Response(206, content=BLOB[start:])
        return httpx.Response(200, content=BLOB)

    return httpx.Client(transport=httpx.MockTransport(handle))


def test_download_resumes_from_partial_file(tmp_path):
    dest = tmp_path / "m.gguf"
    (tmp_path / "m.gguf.part").write_bytes(BLOB[:1000])
    calls: list[str] = []
    download("http://x/m", dest, SHA, len(BLOB), client=ranged_server(calls))
    assert calls == ["bytes=1000-"]
    assert dest.read_bytes() == BLOB and not (tmp_path / "m.gguf.part").exists()


def test_download_rejects_corrupt_file_and_cleans_up(tmp_path):
    dest = tmp_path / "m.gguf"
    with pytest.raises(DownloadError, match="checksum"):
        download("http://x/m", dest, "0" * 64, len(BLOB), client=ranged_server([]))
    assert not dest.exists() and not (tmp_path / "m.gguf.part").exists()


def test_gpu_parse_and_pick():
    # real output on a 16 GB laptop: the integrated GPU reports a share of system RAM
    out = """Available devices:
  Vulkan0: Intel(R) UHD Graphics (TGL GT1) (11785 MiB, 7490 MiB free)
  Vulkan1: NVIDIA GeForce RTX 2050 (4096 MiB, 3756 MiB free)
"""
    gpus = gpu.parse_devices(out)
    assert [g.id for g in gpus] == ["Vulkan0", "Vulkan1"]
    assert gpus[0].name == "Intel(R) UHD Graphics (TGL GT1)"
    ram = 15700
    assert gpu.pick_gpu(gpus, 535 * 2**20, ram).id == "Vulkan1"  # the dedicated card
    assert gpu.pick_gpu(gpus, 4000 * 2**20, ram) is None  # does not fit the dedicated card
    assert gpu.pick_gpu(gpus[:1], 535 * 2**20, ram) is None  # integrated only: use the CPU
    assert gpu.pick_gpu([], 1, ram) is None


def small_pdf(path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "A first paragraph that the reader translates.")
    doc.save(path)
    return path


async def test_setup_open_and_close_a_book(tmp_path):
    settings = Settings(data_dir=tmp_path / "data", model_dir=tmp_path / "models")
    runtime = Runtime(settings, None, backend="fake")
    app = create_desktop_app(runtime)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        assert (await c.get("/api/desktop/state")).json()["phase"] == "setup"
        assert (await c.get("/api/book")).status_code == 409  # no book yet
        await c.post("/api/desktop/start", json={"allow_gpu": False})
        assert runtime.phase is Phase.READY and runtime.prefs.gpu_consent is False

        bad = await c.post("/api/desktop/open", json={"path": str(tmp_path / "missing.pdf")})
        assert bad.status_code == 400
        pdf = small_pdf(tmp_path / "book.pdf")
        await c.post("/api/desktop/open", json={"path": str(pdf)})
        for _ in range(200):
            if runtime.phase is Phase.READING:
                break
            await asyncio.sleep(0.02)
        assert runtime.phase is Phase.READING
        assert (await c.get("/api/book")).json()["page_count"] == 1
        assert (await c.get("/api/desktop/state")).json()["recent"][0]["path"] == str(pdf)

        await c.post("/api/desktop/close")
        assert runtime.phase is Phase.READY and runtime.reader is None
    await runtime.shutdown()
    # choices survive a restart
    assert Runtime(settings, None, backend="fake").prefs.gpu_consent is False


async def test_engine_error_is_reported_and_retryable(tmp_path):
    settings = Settings(data_dir=tmp_path / "data", model_dir=tmp_path / "models")
    model = ModelSpec("m", "http://127.0.0.1:9/m.gguf", SHA, len(BLOB), "M")  # unreachable
    runtime = Runtime(settings, tmp_path / "no-llama", model=model)
    await runtime.start_engine(allow_gpu=False)
    assert runtime.phase is Phase.ERROR and runtime.message
    assert runtime.state()["model"]["present"] is False


async def test_switch_engine_from_home(tmp_path, monkeypatch):
    """From READY a new GPU choice restarts the engine and is saved; without a GPU it says so."""
    from scholarflow.desktop import runtime as rt

    stopped = []

    class FakeServer:
        url = "http://127.0.0.1:1"

        def __init__(self, **kw):
            self.extra = kw["extra_args"]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            stopped.append(self)

    s = Settings(data_dir=tmp_path, model_dir=tmp_path)
    (tmp_path / DEFAULT_MODEL.filename).write_bytes(b"x")
    monkeypatch.setattr(rt, "LlamaServer", FakeServer)
    monkeypatch.setattr(rt, "warm_up", lambda _u: None)
    monkeypatch.setattr(rt.gpu, "list_gpus", lambda _b: [])
    runtime = Runtime(s, llama_dir=None, model=DEFAULT_MODEL, backend="llama")
    monkeypatch.setattr(runtime, "_binary", lambda f: tmp_path / "llama-server")

    await runtime.start_engine(allow_gpu=False)
    assert runtime.phase is rt.Phase.READY and runtime.message == ""
    await runtime.start_engine(allow_gpu=True)  # switch: old server stopped, no GPU found
    assert len(stopped) == 1 and runtime.phase is rt.Phase.READY
    assert runtime.device == "cpu" and "GPU" in runtime.message
    assert runtime._load_prefs().gpu_consent is True
    assert rt.cpu_threads() >= 2
