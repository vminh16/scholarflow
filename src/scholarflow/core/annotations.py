"""Reader annotations (highlights, notes) and the last reading position (docs/02 §5.1b).

They live outside the PDF: the original file, its hash and every cache stay untouched.
Validation here is the trust boundary for what the browser sends.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime

from scholarflow.core.models import Book

KINDS = ("highlight", "note")
COLORS = ("yellow", "green", "blue", "pink")
SCALES = ("auto", "page-width", "page-fit")
MAX_RECTS = 500
MAX_QUOTE = 2_000
MAX_NOTE = 10_000
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

Rect = tuple[float, float, float, float]  # normalized to the page, like Block.bbox


@dataclass(slots=True)
class Annotation:
    id: str
    book_id: str
    page: int
    kind: str
    rects: list[Rect]
    color: str = "yellow"
    quote: str = ""
    note: str = ""
    block_id: str = ""
    created: str = ""
    updated: str = ""


@dataclass(slots=True)
class ReaderState:
    book_id: str
    page: int = 0
    scale: float | str = "auto"


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _rect(r) -> Rect:
    if not isinstance(r, list | tuple) or len(r) != 4:
        raise ValueError("a rect is [x0, y0, x1, y1]")
    x0, y0, x1, y1 = (float(v) for v in r)
    if not (0 <= x0 <= x1 <= 1 and 0 <= y0 <= y1 <= 1):
        raise ValueError("rect coordinates must be normalized to [0, 1] with x0 <= x1, y0 <= y1")
    return (x0, y0, x1, y1)


def _str(d: dict, key: str, limit: int) -> str:
    v = d.get(key, "")
    if not isinstance(v, str):
        raise ValueError(f"{key} must be a string")
    if len(v) > limit:
        raise ValueError(f"{key} is longer than {limit} characters")
    return v


def parse_annotation(d: dict, book: Book, ann_id: str) -> Annotation:
    """Raise ValueError on anything the reader could not have produced for this book."""
    if not isinstance(d, dict):
        raise ValueError("annotation must be an object")
    if not UUID_RE.match(ann_id):
        raise ValueError("id must be a lowercase UUID")
    if d.get("book_id") != book.id:
        raise ValueError("annotation belongs to another book")
    page = d.get("page")
    if not isinstance(page, int) or isinstance(page, bool) or not 0 <= page < book.page_count:
        raise ValueError("page out of range")
    kind = d.get("kind")
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    color = d.get("color", "yellow")
    if color not in COLORS:
        raise ValueError(f"color must be one of {COLORS}")
    raw = d.get("rects")
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_RECTS:
        raise ValueError(f"rects must hold 1..{MAX_RECTS} rects")
    block_id = _str(d, "block_id", 64)
    if block_id and not any(b.id == block_id for b in book.blocks):
        raise ValueError("unknown block_id")
    return Annotation(
        ann_id, book.id, page, kind, [_rect(r) for r in raw], color,
        _str(d, "quote", MAX_QUOTE), _str(d, "note", MAX_NOTE), block_id,
    )  # fmt: skip


def parse_state(d: dict, book: Book) -> ReaderState:
    if not isinstance(d, dict):
        raise ValueError("state must be an object")
    page = d.get("page", 0)
    if not isinstance(page, int) or isinstance(page, bool) or not 0 <= page < book.page_count:
        raise ValueError("page out of range")
    scale = d.get("scale", "auto")
    if isinstance(scale, bool) or not (
        scale in SCALES or (isinstance(scale, int | float) and 0.25 <= scale <= 5)
    ):
        raise ValueError(f"scale must be 0.25..5 or one of {SCALES}")
    return ReaderState(book.id, page, scale)
