"""Resumable download with SHA-256 verification.

Bytes go to `<dest>.part`; an interrupted download continues from its size with an HTTP Range
request. The file is renamed to `dest` only after the checksum matches, so a present `dest` is
always complete.
"""

import hashlib
import os
from collections.abc import Callable
from pathlib import Path

import httpx

CHUNK = 1 << 20
Progress = Callable[[int, int], None]  # (bytes done, bytes total)


class DownloadError(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(CHUNK):
            h.update(block)
    return h.hexdigest()


def download(
    url: str,
    dest: Path,
    sha256: str,
    size: int,
    on_progress: Progress = lambda done, total: None,
    cancelled: Callable[[], bool] = lambda: False,
    client: httpx.Client | None = None,
) -> Path:
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    done = part.stat().st_size if part.exists() else 0
    if done > size:  # a different file was there: start over
        part.unlink()
        done = 0
    # shortcut: one HTTP stream; switch to parallel Range chunks if users report slow downloads
    http = client or httpx.Client(follow_redirects=True, timeout=httpx.Timeout(30, read=60))
    try:
        if done < size:
            headers = {"Range": f"bytes={done}-"} if done else {}
            with http.stream("GET", url, headers=headers) as r:
                if r.status_code == 200 and done:  # server ignored the Range: rewrite from 0
                    done = 0
                elif r.status_code not in (200, 206):
                    raise DownloadError(f"HTTP {r.status_code} from {url}")
                with part.open("r+b" if done else "wb") as f:
                    f.seek(done)
                    for block in r.iter_bytes(CHUNK):
                        if cancelled():
                            raise DownloadError("cancelled")
                        f.write(block)
                        done += len(block)
                        on_progress(done, size)
    except httpx.HTTPError as exc:
        raise DownloadError(f"network error: {exc}") from exc
    finally:
        if client is None:
            http.close()
    if part.stat().st_size != size or _sha256(part) != sha256:
        part.unlink()  # corrupt: the next attempt starts clean
        raise DownloadError("checksum mismatch, the download was corrupted; try again")
    os.replace(part, dest)
    return dest
