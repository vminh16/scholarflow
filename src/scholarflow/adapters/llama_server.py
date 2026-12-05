"""A llama.cpp `llama-server` child process: start, wait until healthy, stop.

The flags are tuned for a weak CPU-only machine (measured, see docs/04); GPU offload is opt-in
through `extra_args`.
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

from scholarflow.config import require_ram_mb


def low_priority() -> dict:
    """Popen kwargs that start the child below normal priority (nice 10 / BELOW_NORMAL)."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.BELOW_NORMAL_PRIORITY_CLASS}
    return {"preexec_fn": lambda: os.nice(10)}


class LlamaServer:
    def __init__(
        self,
        binary: Path,
        model: Path,
        port: int,
        threads: int,
        ctx: int = 4096,
        min_ram_mb: int = 3500,
        extra_args: tuple[str, ...] = (),  # e.g. ("-ngl", "99") to offload to a GPU
    ):
        self.cmd = [
            str(binary),
            "-m",
            str(model),
            "--port",
            str(port),
            "-t",
            str(threads),
            "-c",
            str(ctx),
            "--no-webui",
            "-np",
            "1",
            # weights stay in the mmapped file (page cache the kernel can reclaim) instead of a 1.7 GB
            # private copy: anon RSS 2362 -> 679 MB at the same speed (docs/04 v0.1.2, measured)
            "--no-repack",
            # Short single-shot prompts do not justify retaining host prompt states.
            "--cache-ram",
            "0",
            # Hybrid models have large recurrent checkpoints: retain at most one per slot.
            "--ctx-checkpoints",
            "1",
            # Qwen3.5 templates think by default: 400 hidden tokens and no answer vs 25 tokens (measured)
            "--reasoning-budget",
            "0",
            *extra_args,
        ]
        self.url = f"http://127.0.0.1:{port}"
        self.min_ram_mb = min_ram_mb

    def __enter__(self):
        require_ram_mb(self.min_ram_mb)
        # log to a file: an unread PIPE fills up and blocks the server
        self.log = tempfile.NamedTemporaryFile("w+", prefix="llama-server-", suffix=".log")
        try:
            # low priority: the reader UI gets the CPU first when it needs it (scrolling, PDF render)
            self.proc = subprocess.Popen(
                self.cmd, stdout=self.log, stderr=subprocess.STDOUT, **low_priority()
            )
            deadline = time.time() + 300
            while time.time() < deadline:
                if self.proc.poll() is not None:
                    self.log.seek(0)
                    raise RuntimeError(self.log.read()[-800:])
                try:
                    if httpx.get(f"{self.url}/health", timeout=2).status_code == 200:
                        return self
                except httpx.HTTPError:
                    pass
                time.sleep(1)
            raise TimeoutError("llama-server did not become healthy")
        except BaseException:
            if hasattr(self, "proc"):
                self.__exit__(None, None, None)
            else:
                self.log.close()
            raise

    def __exit__(self, *exc):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.log.close()
