"""Fill desktop/src-tauri/resources/ before `tauri build`.

    resources/llama/{cpu,vulkan}/   pinned llama.cpp release builds (checksummed)
    resources/backend/              the Python backend frozen with PyInstaller (one folder)

usage (from the repo root):  uv run python desktop/scripts/prepare_resources.py [--skip-backend]
Runs on the target OS: PyInstaller cannot cross-compile, so CI runs it once per platform.
"""

import argparse
import hashlib
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DESKTOP = ROOT / "desktop"
RESOURCES = DESKTOP / "src-tauri" / "resources"
CACHE = DESKTOP / ".cache"

# Bump together: tag, file names and SHA-256 from the GitHub release page (asset digests).
LLAMA_TAG = "b13007"
LLAMA = {
    "linux": {
        "cpu": ("llama-b13007-bin-ubuntu-x64.tar.gz",
                "c6b8e8aae5298804cb811eee195a4424464351ad2fa172eecf504a0da86fd7f1"),
        "vulkan": ("llama-b13007-bin-ubuntu-vulkan-x64.tar.gz",
                   "4370a434692765106f6be3f57992286e4193bd868c282ee99e82a6b2c7275379"),
    },
    "windows": {
        "cpu": ("llama-b13007-bin-win-cpu-x64.zip",
                "ccabb7900ef842f72679b64845596c9fe67f17e6a3881c820bee56c58991ad26"),
        "vulkan": ("llama-b13007-bin-win-vulkan-x64.zip",
                   "ee8d80dd6574c042df8693a0c2a4e872eae0fa4b11f7650fe1e3d6b8782d3db0"),
    },
}  # fmt: skip


def platform() -> str:
    if sys.platform.startswith("linux"):
        return "linux"
    if sys.platform == "win32":
        return "windows"
    raise SystemExit(f"unsupported platform for packaging: {sys.platform}")


def fetch(name: str, sha256: str) -> Path:
    path = CACHE / name
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        url = f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_TAG}/{name}"
        print(f"download {url}")
        urllib.request.urlretrieve(url, path.with_suffix(".part"))
        path.with_suffix(".part").rename(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != sha256:
        path.unlink()
        raise SystemExit(f"{name}: sha256 {digest} != pinned {sha256}")
    return path


def extract_flat(archive: Path, dest: Path) -> None:
    """Archives wrap the files in one top folder (llama-bNNNN/); llama-server needs its libs beside it."""
    shutil.rmtree(dest, ignore_errors=True)
    tmp = dest.with_name(dest.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
    else:
        with tarfile.open(archive) as t:
            t.extractall(tmp, filter="tar")
    entries = list(tmp.iterdir())
    top = entries[0] if len(entries) == 1 and entries[0].is_dir() else tmp
    top.rename(dest) if top is not tmp else tmp.rename(dest)
    shutil.rmtree(tmp, ignore_errors=True)
    exe = "llama-server.exe" if platform() == "windows" else "llama-server"
    if not (dest / exe).is_file():
        raise SystemExit(f"{exe} not found in {archive.name}")
    # the release ships ~25 tools; the app runs only the server and its shared libraries
    for f in dest.iterdir():
        if f.is_file() and f.name not in (exe, "LICENSE") and not (".so" in f.name or f.suffix == ".dll"):
            f.unlink()


def prepare_llama() -> None:
    for flavour, (name, sha) in LLAMA[platform()].items():
        extract_flat(fetch(name, sha), RESOURCES / "llama" / flavour)
        print(f"llama/{flavour}: ok")


def prepare_backend() -> None:
    subprocess.run(["npm", "run", "build"], cwd=ROOT / "web", check=True, shell=platform() == "windows")
    out = RESOURCES / "backend"
    shutil.rmtree(out, ignore_errors=True)
    subprocess.run(
        [
            sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir",
            "--name", "scholarflow-backend",
            "--distpath", str(CACHE / "dist"), "--workpath", str(CACHE / "pyi"),
            "--specpath", str(CACHE),
            "--collect-data", "scholarflow",  # static UI and the seed glossary
            "--collect-submodules", "uvicorn",
            "--exclude-module", "ctranslate2", "--exclude-module", "sacrebleu",
            "--exclude-module", "sentencepiece", "--exclude-module", "tkinter",
            str(DESKTOP / "scripts" / "backend_entry.py"),
        ],
        check=True,
    )  # fmt: skip
    shutil.copytree(CACHE / "dist" / "scholarflow-backend", out)
    # PyMuPDF ships an ONNX layout model and C headers; the parser uses neither (-50 MB)
    for unused in ("pymupdf/layout", "pymupdf/mupdf-devel"):
        shutil.rmtree(out / "_internal" / unused, ignore_errors=True)
    print(f"backend: ok ({sum(f.stat().st_size for f in out.rglob('*') if f.is_file()) >> 20} MB)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-backend", action="store_true")
    ap.add_argument("--skip-llama", action="store_true")
    args = ap.parse_args()
    if not args.skip_llama:
        prepare_llama()
    if not args.skip_backend:
        prepare_backend()
