"""GPUs visible to llama.cpp, from `llama-server --list-devices` of the Vulkan build.

Only called after the user agrees to a GPU scan. Any failure means "no usable GPU".
"""

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

# e.g. "  Vulkan0: NVIDIA GeForce RTX 2050 (4096 MiB, 3890 MiB free)"
DEVICE = re.compile(
    r"^\s*(?P<id>\w+): (?P<name>.+?) \((?P<total>\d+) MiB, (?P<free>\d+) MiB free\)"
)


@dataclass(frozen=True, slots=True)
class Gpu:
    id: str
    name: str
    total_mib: int
    free_mib: int


def parse_devices(output: str) -> list[Gpu]:
    gpus = []
    for line in output.splitlines():
        if m := DEVICE.match(line):
            gpus.append(Gpu(m["id"], m["name"], int(m["total"]), int(m["free"])))
    return gpus


def list_gpus(vulkan_server: Path, timeout: float = 20) -> list[Gpu]:
    if not vulkan_server.is_file():
        return []
    try:
        out = subprocess.run(
            [str(vulkan_server), "--list-devices"],
            capture_output=True, text=True, timeout=timeout, check=False,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return []
    return parse_devices(out.stdout + out.stderr)


def pick_gpu(gpus: list[Gpu], model_bytes: int, system_ram_mib: int) -> Gpu | None:
    """The dedicated GPU with most free memory, if weights plus ~512 MiB of buffers fit.

    llama.cpp does not say which GPUs are integrated. They report a share of system RAM as their
    memory (an Intel UHD on a 16 GB laptop: 11785 MiB), so a device claiming half the RAM or more
    is treated as integrated: slower than the CPU path and it would compete for the same RAM.
    """
    need = model_bytes // 2**20 + 512
    dedicated = [g for g in gpus if not system_ram_mib or g.total_mib < system_ram_mib // 2]
    best = max(dedicated, key=lambda g: g.free_mib, default=None)
    return best if best and best.free_mib >= need else None
