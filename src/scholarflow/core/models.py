"""Domain model: a book is an ordered list of blocks; protected spans live outside the text."""

from dataclasses import dataclass, field
from enum import StrEnum


class BlockKind(StrEnum):
    TEXT = "text"
    HEADING = "heading"
    DISPLAY_MATH = "display_math"  # shown as a crop of the original page, never translated
    FIGURE = "figure"
    CODE = "code"

    @property
    def translatable(self) -> bool:
        return self in (BlockKind.TEXT, BlockKind.HEADING)


class SpanKind(StrEnum):
    MATH = "m"  # inline LaTeX
    CODE = "c"  # identifiers, monospace
    REF = "r"  # "Figure 6.11", "(6.56)"


@dataclass(frozen=True, slots=True)
class MathSource:
    page: int  # 0-based, may differ from the paragraph's page
    bbox: tuple[float, float, float, float]  # normalized to the displayed page
    uncertain: bool


@dataclass(frozen=True, slots=True)
class Span:
    kind: SpanKind
    value: str
    source: MathSource | None = None


@dataclass(slots=True)
class Block:
    id: str
    index: int
    page: int  # 0-based
    kind: BlockKind
    bbox: tuple[float, float, float, float]  # normalized to the page, (x0, y0, x1, y1) in [0, 1]
    text: str  # source text, protected spans replaced by tags like <m1/>
    spans: dict[str, Span] = field(default_factory=dict)  # "<m1/>" -> Span
    section: str = ""  # TOC path, e.g. "6 Deep Feedforward Networks > 6.5 Back-Propagation"


@dataclass(slots=True)
class Book:
    id: str  # sha256 of the file
    title: str
    page_count: int
    blocks: list[Block]


class Status(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FLAGGED = "flagged"  # translated, but QA still failed after retries
    ERROR = "error"


@dataclass(slots=True)
class Translation:
    block_id: str
    text: str
    status: Status
    issues: list[str] = field(default_factory=list)


def _span_from_dict(d: dict) -> Span:
    source = d.get("source")
    return Span(
        SpanKind(d["kind"]),
        d["value"],
        MathSource(source["page"], tuple(source["bbox"]), source["uncertain"]) if source else None,
    )


def book_from_dict(d: dict) -> Book:
    """Inverse of dataclasses.asdict(book): the parsed-book cache and the HTTP payload."""
    blocks = [
        Block(
            b["id"],
            b["index"],
            b["page"],
            BlockKind(b["kind"]),
            tuple(b["bbox"]),
            b["text"],
            {k: _span_from_dict(s) for k, s in b["spans"].items()},
            b.get("section", ""),
        )  # fmt: skip
        for b in d["blocks"]
    ]
    return Book(d["id"], d["title"], d["page_count"], blocks)
