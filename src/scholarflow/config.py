"""Runtime settings from environment variables (see .env.example); CLI flags override them."""

import os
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


def available_ram_mb() -> int:
    """Read Linux MemAvailable in MiB (0 if unavailable) to avoid OOM crashes on 0-swap hosts."""
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    except OSError:
        pass
    return 0


def require_ram_mb(min_mb: int = 3500) -> int:
    avail = available_ram_mb()
    if min_mb > 0 and avail < min_mb:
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
