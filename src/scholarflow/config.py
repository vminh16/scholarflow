"""Runtime settings from environment variables (see .env.example); CLI flags override them."""

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(slots=True)
class Settings:
    llm_base_url: str = field(
        default_factory=lambda: os.getenv("SCHOLARFLOW_LLM_BASE_URL", "http://127.0.0.1:8080/v1")
    )
    llm_model: str = field(
        default_factory=lambda: os.getenv(
            "SCHOLARFLOW_LLM_MODEL", "scholarflow-qwen3.5-0.8b-sft-v2-Q4_K_M"
        )
    )
    llm_api_key: str = field(default_factory=lambda: os.getenv("SCHOLARFLOW_LLM_API_KEY", ""))
    source_lang: str = field(default_factory=lambda: os.getenv("SCHOLARFLOW_SOURCE_LANG", "en"))
    target_lang: str = field(default_factory=lambda: os.getenv("SCHOLARFLOW_TARGET_LANG", "vi"))
    data_dir: Path = field(
        default_factory=lambda: Path(
            os.getenv("SCHOLARFLOW_DATA_DIR", "~/.cache/scholarflow")
        ).expanduser()
    )
    model_dir: Path = field(
        default_factory=lambda: Path(
            os.getenv(
                "SCHOLARFLOW_MODEL_DIR",
                str(Path.home() / ".cache" / "scholarflow" / "models"),
            )
        ).expanduser()
    )
    workers: int = 1  # CPU-only: one llama.cpp request at a time is usually fastest
    prefetch_pages: int = 2
    max_retries: int = 2


def _meminfo_mb(key: str) -> int:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith(f"{key}:"):
                return int(line.split()[1]) // 1024
    except OSError:
        pass
    return 0


def _windows_memory_mb() -> tuple[int, int]:
    """(available, total) MiB from GlobalMemoryStatusEx."""
    import ctypes

    class MemoryStatus(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return 0, 0
    return status.ullAvailPhys >> 20, status.ullTotalPhys >> 20


def available_ram_mb() -> int:
    """Free RAM in MiB (0 if unknown) to avoid OOM crashes on 0-swap hosts."""
    if sys.platform == "win32":
        return _windows_memory_mb()[0]
    return _meminfo_mb("MemAvailable")


def total_ram_mb() -> int:
    if sys.platform == "win32":
        return _windows_memory_mb()[1]
    return _meminfo_mb("MemTotal")


def require_ram_mb(min_mb: int = 3500) -> int:
    avail = available_ram_mb()
    if min_mb > 0 and 0 < avail < min_mb:  # 0: unknown platform, do not block
        raise RuntimeError(
            f"Insufficient available RAM ({avail} MiB < {min_mb} MiB required for llama-server); "
            "close other tasks first or pass --min-ram-mb 0"
        )
    return avail


def write_atomic(path: Path, text: str) -> None:
    """A crash mid-write must not leave a truncated JSON that breaks the next start."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
