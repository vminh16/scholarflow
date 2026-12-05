"""PDF (born-digital, one column) -> Book IR. Implements core.ports.BookParser.

Works on characters, not on PyMuPDF blocks: Chrome-printed books (Goodfellow *Deep Learning*)
split one visual line into several out-of-order lines, draw "_" in code as a separate glyph and
put fraction numerators on their own baseline. So:

1. chars (ligatures expanded) -> visual lines by baseline; small glyphs (scripts) attach to the
   nearest full-size line.
2. each char is math (font / Unicode / script), code (typewriter font), text, or neutral
   (space, digit, operator); neutrals between two math chars join the math run.
3. math runs -> LaTeX: baseline offsets give ^{} / _{}, a superscript+subscript pair with no base
   is a \\frac, CMMIB -> \\boldsymbol, CMSY capitals -> \\mathcal, accents -> \\hat etc.
4. lines -> header/footer (dropped), heading, display math, code, text; figure captions anchor
   crops to nearby raster images, vector paths and their labels.
5. text lines -> paragraphs (indent, gap, short last line, bullets), dehyphenated with a
   vocabulary of hyphenated words seen mid-line; a paragraph cut by a page break is re-joined.
6. protected spans become <mK/> <cK/> <rK/> tags (core.tags.TagWriter).

Two-column pages are read column by column (_columns). Out of scope: scanned books, Tagged-PDF reading order.
"""

import hashlib
import itertools
import re
import statistics
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import pymupdf

from scholarflow.core.models import Block, BlockKind, Book, MathSource, SpanKind
from scholarflow.core.tags import TagWriter

PARSER_VERSION = "24"  # bump when output changes: invalidates the parsed-book cache

MATH_FONT = re.compile(
    r"CMMI|CMSY|CMBSY|CMEX|MSBM|MSAM|EU[FS]M|rsfs|Math|Symbol|MT(Extra|Symbol)|SansSerif|"
    r"STIX|LatinModern|Libertinus|NewTX|txsy|txex|pxsy|pxex|Asana|XITS",
    re.I,
)
CODE_FONT = re.compile(
    r"CMTT|Typewriter|Mono|Courier|Inconsolata|Consola|Menlo|Monaco|SourceCode", re.I
)
TEX_ROMAN = re.compile(
    r"^CM(R|BX)\d", re.I
)  # math roman in Chrome-printed books, body text otherwise
NEUTRAL = set(" =+-−()[]{},.0123456789|/<>:;'*!")
REF_RE = re.compile(
    r"\b(?:Figures?|Fig\.|Tables?|Sections?|Chapters?|Equations?|Eqs?\.|Algorithms?)\s+\d+(?:\.\d+)*"
    r"|\(\d+\.\d+\)",
    re.I,
)
CAPTION_RE = re.compile(
    r"^(?:(?i:figure)|(?i:fig\.))\s+\d+(?:\.\d+)*"
    r"(?:[:.](?!\d)|(?=\s|$)(?!\s+(?i:(?:(?:also|further)\s+)?(?:shows?|illustrates?|depicts?|demonstrates?|presents?|gives?|compares?|is|was|can))\b))"
)
BULLET = "•"
MAX_CHARS = 600  # a 2000-char paragraph is ~80 s on CPU per (re)try: translate it in pieces
SENTENCE_END = re.compile(r"(?<=[.?!])\s+(?=[A-Z(])|(?<=[。？！])")
# Chinese/Japanese/Korean: no space where a line wraps, and ~3x the meaning per character
CJK = re.compile(r"[\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uff00-\uffef]")

GREEK = dict(
    zip(
        "αβγδϵεζηθϑικλμνξπϖρϱσςτυϕφχψωΓΔΘΛΞΠΣΥΦΨΩ",
        "alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu "
        "xi pi varpi rho varrho sigma varsigma tau upsilon phi varphi chi psi omega Gamma Delta "
        "Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega".split(),
        strict=True,
    )
)
SYMBOLS = {
    "∂": r"\partial",
    "∇": r"\nabla",
    "←": r"\leftarrow",
    "→": r"\to",
    "↦": r"\mapsto",
    "⇒": r"\Rightarrow",
    "⇔": r"\Leftrightarrow",
    "×": r"\times",
    "−": "-",
    "·": r"\cdot",
    "⋅": r"\cdot",
    "⊙": r"\odot",
    "⊗": r"\otimes",
    "⊕": r"\oplus",
    "∘": r"\circ",
    "∑": r"\sum",
    "∏": r"\prod",
    "∫": r"\int",
    "∈": r"\in",
    "∉": r"\notin",
    "≤": r"\le",
    "≥": r"\ge",
    "≈": r"\approx",
    "≠": r"\ne",
    "≡": r"\equiv",
    "∞": r"\infty",
    "⊤": r"\top",
    "′": r"\prime",
    "∀": r"\forall",
    "∃": r"\exists",
    "∥": r"\|",
    "∗": "*",
    "…": r"\ldots",
    "⋯": r"\cdots",
    "∼": r"\sim",
    "∝": r"\propto",
    "⊂": r"\subset",
    "⊆": r"\subseteq",
    "∪": r"\cup",
    "∩": r"\cap",
    "√": r"\surd",
    "ℓ": r"\ell",
    "∅": r"\emptyset",
    "±": r"\pm",
    "⟨": r"\langle",
    "⟩": r"\rangle",
    "{": r"\{",
    "}": r"\}",
    "#": r"\#",
    "%": r"\%",
    "&": r"\&",
    "_": r"\_",
    "$": r"\$",
    "µ": r"\mu",
    "Ω": r"\Omega",
    "\\": r"\backslash",
    "~": r"\sim",
    "^": r"\wedge",
    "|": "|",
}
ACCENTS = {"ˆ": r"\hat", "^": r"\hat", "˜": r"\tilde", "¯": r"\bar", "˙": r"\dot", "¨": r"\ddot"}
OPERATORS = {
    "exp",
    "log",
    "ln",
    "max",
    "min",
    "sin",
    "cos",
    "tan",
    "tanh",
    "det",
    "arg",
    "sup",
    "inf",
    "lim",
    "dim",
    "ker",
    "Pr",
    "gcd",
}  # built into KaTeX; others: \\operatorname


@lru_cache(maxsize=512)
def _math_font(font: str) -> bool:
    return bool(MATH_FONT.search(font))


@lru_cache(maxsize=512)
def _code_font(font: str) -> bool:
    return bool(CODE_FONT.search(font))


@dataclass(slots=True)
class Ch:
    c: str
    font: str
    size: float
    bold: bool
    x0: float
    y0: float
    x1: float
    y1: float
    base: float  # baseline (origin y)
    kind: str = "T"  # M math | C code | T text | N neutral
    accent: str = ""
    lig: bool = False  # tail of an expanded ligature ("ﬃ" -> f, f, i)
    italic: bool = False
    prose_marker: bool = False
    original_base: float | None = None
    fraction: str | None = None  # empty for a stack that needs the source crop


Segment = tuple[str, str] | tuple[str, str, MathSource]  # math carries its glyph geometry


@dataclass(slots=True)
class Line:
    chars: list[Ch]
    base: float
    size: float
    x0: float = 0
    x1: float = 0
    y0: float = 0
    y1: float = 0
    role: str = "text"  # text | heading | display | code
    segs: list[Segment] = field(default_factory=list)  # (t|m|c, value[, source])
    alignment: float | None = None  # relation column, also carried by fraction rows

    @property
    def plain(self) -> str:
        return "".join(c.c for c in self.chars)


@dataclass(slots=True)
class Para:
    kind: BlockKind
    page: int
    rect: list[float]  # x0, y0, x1, y1 in points
    segs: list[Segment]
    last: Line | None = None  # None: not extendable (figure)
    first: Line | None = None
    body_x: float = -1  # x of continuation lines, known from the 2nd line


class PdfParser:
    def parse(self, path: str) -> Book:
        data = Path(path).read_bytes()
        doc = pymupdf.open(stream=data, filetype="pdf")
        seen: dict = {}
        pages = [_chars(p, seen) for p in doc]
        all_chars = [c for page in pages for c in page if not c.c.isspace()]
        if not all_chars:
            raise ValueError("no text layer: scanned PDFs are not supported in v0.1")
        sizes = Counter(round(c.size, 1) for c in all_chars)
        fonts = Counter(c.font for c in all_chars)
        self.body = sizes.most_common(1)[0][0]
        self.roman_is_math = not TEX_ROMAN.match(fonts.most_common(1)[0][0])
        furniture: list[list[Line]] = [[] for _ in pages]
        page_groups = [
            [
                self._lines(g, page, furniture[page.number])
                for g in _columns(chars, page.rect, self.body)
            ]
            for page, chars in zip(doc, pages, strict=True)
        ]
        # Repeated marginal text is furniture even without a page number (licenses,
        # publisher URLs). Count pages, so repeated labels on one page do not qualify.
        marginal = Counter()
        for page, groups in zip(doc, page_groups, strict=True):
            marginal.update(
                {
                    ln.plain.strip()
                    for g in groups
                    for ln in g
                    if ln.y1 < 0.08 * page.rect.height or ln.y0 > 0.91 * page.rect.height
                }
            )
        for page, groups in zip(doc, page_groups, strict=True):
            for group in groups:
                removed = [
                    ln
                    for ln in group
                    if (ln.y1 < 0.08 * page.rect.height or ln.y0 > 0.91 * page.rect.height)
                    and marginal[ln.plain.strip()] >= 3
                ]
                if not removed:
                    continue
                furniture[page.number].extend(removed)
                ids = {id(ln) for ln in removed}
                group[:] = [ln for ln in group if id(ln) not in ids]
        page_lines = [[ln for g in groups for ln in g] for groups in page_groups]
        self.spacing = _line_spacing(page_lines, self.body)
        self.hyphenated = {
            w.lower()
            for lines in page_lines
            for ln in lines
            for w in re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)+(?=\W)", ln.plain)
        }
        paras: list[Para] = []
        for i, groups in enumerate(page_groups):
            page = doc[i]
            self._native = page.get_text(
                "dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
            )["blocks"]
            self._vectors = None
            ps = [p for lines in self._graphics(page, self._figures(page, groups))
                  for p in self._paragraphs(i, lines, page.rect)]  # fmt: skip
            ps = _algorithms(page, ps)
            _fit_display_math(page, ps, page_lines[i], furniture[i])
            paras += ps
        paras = self._join_pages(paras)
        paras = [q for p in paras for q in _split_long(p)]
        blocks = []
        per_page: Counter[int] = Counter()
        for p in paras:
            page = doc[p.page]
            rect = pymupdf.Rect(p.rect)
            if p.kind in (BlockKind.FIGURE, BlockKind.DISPLAY_MATH):
                rect *= page.rotation_matrix  # get_pixmap clips use displayed page coordinates
            bbox = (rect.x0 / page.rect.width, rect.y0 / page.rect.height,
                    rect.x1 / page.rect.width, rect.y1 / page.rect.height)  # fmt: skip
            n = per_page[p.page]
            per_page[p.page] += 1
            text, spans = _tag(p.segs) if p.kind.translatable else (_code_text(p), {})
            blocks.append(
                Block(
                    f"p{p.page}b{n}",
                    len(blocks),
                    p.page,
                    p.kind,
                    tuple(round(min(max(v, 0), 1), 4) for v in bbox),
                    text,
                    spans,
                )  # fmt: skip
            )
        _assign_sections(blocks, doc.get_toc())
        title = (doc.metadata or {}).get("title") or Path(path).stem
        return Book(hashlib.sha256(data).hexdigest(), title, doc.page_count, blocks)

    # -- lines -------------------------------------------------------------------------
    def _lines(
        self, chars: list[Ch], page: pymupdf.Page, furniture: list[Line] | None = None
    ) -> list[Line]:
        rect = page.rect
        small = 0.8 * self.body
        lines: list[Line] = []
        spaces = [c for c in chars if c.c.isspace()]
        chars = [c for c in chars if not c.c.isspace()]

        def anchor(c: Ch) -> bool:  # starts or extends a line; others attach to the nearest
            return c.size >= small and not c.font.startswith("CMEX")

        for c in sorted((c for c in chars if anchor(c)), key=lambda c: c.base):
            if lines and c.base - lines[-1].base <= 0.35 * self.body:
                lines[-1].chars.append(c)
            else:
                lines.append(Line([c], c.base, c.size))
        # Full-size accents and operator limits can have their own baseline.
        # Attach short math-only rows to the overlapping expression, not a new crop.
        fragments = [
            ln
            for ln in lines
            if len(ln.chars) <= 3
            and all(_math_font(c.font) or c.font in ADVENT_MATH for c in ln.chars)
        ]
        for fragment in fragments:
            near = [
                ln
                for ln in lines
                if ln is not fragment
                and len(ln.chars) >= 5
                and abs(ln.base - fragment.base) < self.body
                and any(
                    abs((c.x0 + c.x1) / 2 - (f.x0 + f.x1) / 2) < self.body
                    for c in ln.chars
                    for f in fragment.chars
                )
            ]
            if near:
                target = min(near, key=lambda ln: abs(ln.base - fragment.base))
                words = re.findall(
                    r"[A-Za-z]{2,}",
                    "".join(c.c if not _math_font(c.font) else " " for c in target.chars),
                )
                if all(w in OPERATORS or w in {"argmax", "argmin"} for w in words):
                    target.role = "display"
                target.chars.extend(fragment.chars)
                lines.remove(fragment)
        orphans: list[Ch] = []
        for c in (c for c in chars if not anchor(c)):
            mid = (c.y0 + c.y1) / 2
            near = [
                ln for ln in lines
                if ln.base - 1.05 * self.body <= mid <= ln.base + 0.6 * self.body
            ]  # fmt: skip
            if near:
                min(near, key=lambda ln: abs(ln.base - c.base)).chars.append(c)
            else:
                orphans.append(c)
        for c in sorted(orphans, key=lambda c: c.base):  # small-print lines (labels, limits)
            own = [ln for ln in lines if ln.size < small and abs(ln.base - c.base) <= 0.35 * c.size]
            if own:
                own[0].chars.append(c)
            else:
                lines.append(Line([c], c.base, c.size))
        for c in spaces:  # a stray space glyph must not start a line of its own
            near = [ln for ln in lines if abs(ln.base - c.base) <= 0.35 * ln.size]
            if near:
                near[0].chars.append(c)
        out = []
        for ln in sorted(lines, key=lambda ln: ln.base):
            ln.chars = _dedupe(sorted(ln.chars, key=lambda c: (c.x0, c.base)))
            ink = [c for c in ln.chars if not c.c.isspace()]
            if not ink:
                continue
            ordinary = [
                c for c in ink if not c.font.startswith("CMEX") and c.c not in "()[]{}"
            ] or ink
            top = 0.8 * statistics.median(c.size for c in ordinary)
            ln.size = statistics.median(c.size for c in ordinary if c.size >= top)
            if ln.size < 0.85 * self.body:
                largest = max(c.size for c in ordinary)
                if ln.size < 0.8 * largest <= 1.2 * self.body and any(
                    _math_font(c.font) or c.c in GREEK for c in ink
                ):
                    # Roman subscript words can outnumber their full-size math bases.
                    # They must not become the reference baseline/size of the line.
                    ln.size = statistics.median(c.size for c in ordinary if c.size >= 0.8 * largest)
            big = [c for c in ink if c.size >= 0.8 * ln.size]
            ln.base = statistics.median(c.base for c in big)
            ln.x0, ln.x1 = min(c.x0 for c in ink), max(c.x1 for c in ink)
            ln.y0, ln.y1 = min(c.y0 for c in ink), max(c.y1 for c in ink)
            self._classify(ln)
            if (
                ln.y0 > 0.65 * rect.height
                and ln.size < 0.95 * self.body
                and ink[0].prose_marker
                and ink[0].c.isdigit()
            ):
                ln.role = "footnote"
            if _is_furniture(ln, rect, self.body):
                if furniture is not None:
                    furniture.append(ln)
            else:
                out.append(ln)
        fraction_bars = None
        for i, ln in enumerate(out):
            if ln.role == "text" and any(_level(c, ln.size, ln.base) < 0 for c in ln.chars):
                if fraction_bars is None:
                    fraction_bars = [
                        (min(a[0], b[0]), max(a[0], b[0]), a[1])
                        for path in page.get_cdrawings()
                        if path["type"] in ("s", "fs")
                        for item in path["items"]
                        if item[0] == "l"
                        for a, b in [(item[1], item[2])]
                        if abs(a[1] - b[1]) < 0.1 and 0 < abs(a[0] - b[0]) < 4 * self.body
                    ]
                _inline_fractions(ln, fraction_bars)
            # Fraction numerators, denominators and a standalone equality/tag can
            # have too little math-font ink to pass the per-line ratio threshold.
            if ln.role != "text" or len(ln.plain) > 60:
                continue
            prose = "".join(c.c if c.kind == "T" else " " for c in ln.chars)
            words = re.findall(r"[^\W\d_]{2,}", prose)
            if words or not (
                any(c.kind == "M" or c.c in "=≈≃" for c in ln.chars)
                or re.fullmatch(r"[\d\s.,()+−-]+", ln.plain)
            ):
                continue
            if any(
                other.role == "display"
                and abs(other.base - ln.base) < 1.5 * self.body
                and min(other.x1, ln.x1)
                > max(other.x0, ln.x0)
                - (8 * self.body if any(c.c in "=≈≃" for c in ln.chars) else 0)
                for other in out[max(0, i - 2) : i + 3]
                if other is not ln
            ):
                ln.role = "display"
        for i, ln in enumerate(out):
            if ln.role == "display":
                # A numerator/denominator borrows the relation column from the
                # adjoining equation row, without crossing a prose boundary.
                candidates = [ln]
                for step in (-1, 1):
                    j = i + step
                    while 0 <= j < len(out) and abs(out[j].base - ln.base) < 1.5 * self.body:
                        if out[j].role != "display":
                            break
                        candidates.append(out[j])
                        j += step
                ln.alignment = next(
                    (c.x0 for row in candidates for c in row.chars if c.c in "=≈≃"), None
                )
            ln.segs = _segments(ln, page, rect)
        return out

    def _classify(self, ln: Line) -> None:
        for i, c in enumerate(ln.chars):
            if c.prose_marker:
                c.kind = "T"
            elif c.c.isspace() or c.c in "_" and not _code_font(c.font):
                c.kind = "N"
            elif _code_font(c.font):
                c.kind = "C"
            elif c.c == BULLET:
                c.kind = "T"
            elif (
                c.font in ADVENT_MATH
                or _math_font(c.font)
                or (self.roman_is_math and TEX_ROMAN.match(c.font))
                or c.c in GREEK
                or (c.c in SYMBOLS and not c.c.isascii())
                or unicodedata.category(c.c) == "Sm"
                and c.c not in "+=<>|~"
                or _is_script(c, ln)
                or _italic_var(ln.chars, i)
            ):
                c.kind = "M"
            elif c.c in NEUTRAL or c.c in ACCENTS:
                c.kind = "N"
            else:
                c.kind = "T"
        if any(c.font in ADVENT_MATH for c in ln.chars) and not re.search(
            r"[A-Za-z]{2,}",
            "".join(c.c if c.kind == "T" and c.font != "AdvP9794" else " " for c in ln.chars),
        ):
            for c in ln.chars:
                c.kind = "M"
        for match in re.finditer(
            r"\b(?:argmax|argmin|" + "|".join(sorted(OPERATORS)) + r")\b", ln.plain
        ):
            before = next(
                (c for c in reversed(ln.chars[: match.start()]) if not c.c.isspace()), None
            )
            after = next((c for c in ln.chars[match.end() :] if not c.c.isspace()), None)
            if any(c and c.kind == "M" for c in (before, after)):
                for c in ln.chars[match.start() : match.end()]:
                    c.kind = "M"
        # Delimiters in a text font still belong to the enclosed math expression.
        stack = []
        for i, ch in enumerate(ln.chars):
            if ch.c in "([{":
                stack.append(i)
            elif ch.c in ")]}":
                if not stack:
                    continue
                start = stack.pop()
                enclosed = ln.chars[start : i + 1]
                prose = "".join(c.c if c.kind == "T" else " " for c in enclosed)
                if any(c.kind == "M" for c in enclosed) and not re.search(r"[A-Za-z]{2,}", prose):
                    for c in enclosed:
                        c.kind = "M"
        _resolve_neutrals(ln.chars)
        ink = [c for c in ln.chars if not c.c.isspace()]
        tail = REF_RE.search(ln.plain[-10:]) if ln.plain.rstrip().endswith(")") else None
        counted = ink[: len(ink) - len(tail.group(0))] if tail else ink  # ignore "(6.56)"
        # Explanatory notes at the right of a display do not turn it into prose.
        for i, ch in enumerate(counted):
            if (
                i
                and ch.c == "("
                and ch.x0 - counted[i - 1].x1 > 2 * self.body
                and sum(c.kind == "M" for c in counted[:i]) >= 0.6 * i
            ):
                counted = counted[:i]
                break
        n = max(len(counted), 1)
        math = sum(c.kind == "M" for c in counted) / n
        code = sum(c.kind == "C" for c in ink) / max(len(ink), 1)
        bold = sum(c.bold for c in ink) / max(len(ink), 1)
        # A URL remains prose even when the publisher sets it in a typewriter font.
        if re.search(
            r"(?:https?://|www\.|[\w-]+\.(?:org|com|edu|net|se)\b)", ln.plain
        ) and not re.search(r"[=(){}]", ln.plain):
            code = 0  # keep C segments protected inline; only the block role changes
        if code >= 0.7:
            ln.role = "code"
        elif (math >= 0.6 and len(counted) > 0) or (
            math >= 0.15
            and len(counted) < 80
            and any(c.c in "=≈≃" for c in counted)
            and any(
                c.c == "("
                and c.x0 - ink[i - 1].x1 > 2 * self.body
                and re.fullmatch(r"\(\d+(?:\.\d+)*\)", "".join(ch.c for ch in ink[i:]))
                for i, c in enumerate(ink)
                if i
            )
        ):
            ln.role = "display"
        elif (
            len(ln.plain.strip()) < 100
            and math < 0.3
            and (bold >= 0.8 or ln.size >= 1.08 * self.body)
        ):
            first = ln.plain.strip()[:1]
            # lowercase: "end for" in an algorithm, or the 2nd line of a heading (joined later)
            ln.role = "heading" if first.isupper() or first.isdigit() else "heading-cont"

    # -- paragraphs --------------------------------------------------------------------
    def _paragraphs(self, page: int, lines: list[Line | Para], rect: pymupdf.Rect) -> list[Para]:
        source_lines = [ln for ln in lines if isinstance(ln, Line)]
        text_lines = [ln for ln in source_lines if ln.role == "text"] or source_lines
        left = Counter(round(ln.x0) for ln in text_lines).most_common(1)[0][0] if text_lines else 0
        right = max((ln.x1 for ln in text_lines), default=rect.width)
        out: list[Para] = []
        for ln in lines:
            if isinstance(ln, Para):
                out.append(ln)
                continue
            cur = out[-1] if out and out[-1].last is not None else None
            kind = {"heading": BlockKind.HEADING, "display": BlockKind.DISPLAY_MATH,
                    "code": BlockKind.CODE}.get(ln.role, BlockKind.TEXT)  # fmt: skip
            if ln.role == "heading-cont" and cur and cur.kind is BlockKind.HEADING:
                kind = BlockKind.HEADING
            if (
                cur
                and cur.kind is BlockKind.TEXT
                and kind is BlockKind.CODE
                and re.fullmatch(r"\w+[.!?,;:]?", ln.plain.strip())
                and self._continues(cur, ln, left, right)
            ):
                kind = BlockKind.TEXT  # a wrapped identifier continues its prose paragraph
            if cur and cur.kind is kind and self._continues(cur, ln, left, right):
                cur.segs = _join(cur.segs, ln.segs, self.hyphenated, kind)
                cur.rect = _union(cur.rect, [ln.x0, ln.y0, ln.x1, ln.y1])
                cur.last = ln
                continue
            out.append(Para(kind, page, [ln.x0, ln.y0, ln.x1, ln.y1], list(ln.segs), ln, ln))
        for p in out:
            if p.kind is BlockKind.TEXT:
                p.segs = _strip_bullet(p.segs)
        return [p for p in out if p.kind is not BlockKind.TEXT or _has_text(p.segs)]

    def _continues(self, para: Para, ln: Line, left: float, right: float) -> bool:
        prev = para.last
        gap = ln.base - prev.base
        if para.kind is BlockKind.DISPLAY_MATH:
            aligned = (
                prev.alignment is not None
                and ln.alignment is not None
                and abs(prev.alignment - ln.alignment) < self.body
            )
            continuation = ln.plain.lstrip().startswith(("=", "≈", "≃"))
            numbered = bool(re.search(r"\(\d+(?:\.\d+)*\)\s*$", ln.plain))
            return (
                0 < gap < 3 * self.spacing
                and (aligned or continuation or numbered)
                or abs(gap) < 3 * self.spacing
                and ln.y0 - prev.y1 < 0.6 * self.body
            )
        if para.kind is BlockKind.HEADING:
            return gap < 1.6 * self.spacing and abs(ln.size - prev.size) < 0.5
        if para.kind is BlockKind.CODE:
            return gap < 1.6 * self.spacing
        if gap > 1.45 * self.spacing or abs(ln.size - prev.size) > 0.12 * prev.size:
            return False
        # Small numbered notes form a single prose region, including their indented next note.
        if para.first.role == "footnote":
            return (
                ln.role in ("text", "footnote")
                and ln.size < 0.95 * self.body
                and abs(ln.x0 - para.first.x0) < 2 * self.body
            )
        if ln.role == "footnote":
            return False
        if ln.plain.lstrip().startswith(BULLET) or CAPTION_RE.match(ln.plain.strip()):
            return False
        prev_text = prev.plain.rstrip()
        if prev.x1 < right - 0.08 * (right - left) and prev_text[-1:] in ".?!:":
            return False  # short last line of a paragraph
        if para.body_x >= 0:
            return abs(ln.x0 - para.body_x) <= 8
        first = para.first
        if first.plain.lstrip().startswith(BULLET):  # item text hangs right of the bullet
            ok = ln.x0 > first.x0 + 2
        else:  # an indented first line, or a block indented as a whole (algorithm body)
            ok = ln.x0 <= first.x0 + 2
        if ok:
            para.body_x = ln.x0
        return ok

    def _figures(self, page: pymupdf.Page, groups: list[list[Line]]) -> list[list[Line | Para]]:
        if not any(
            re.search(r"(?i:figure|fig\.)\s+\d", ln.plain) for group in groups for ln in group
        ):
            return groups
        # Find captions in native lines before visual-baseline merging: a wrapped
        # body paragraph can share a baseline with a caption in the adjacent lane.
        native = self._native
        caption_boxes = []
        for block in native:
            native_lines = block.get("lines", [])
            for i, item in enumerate(native_lines):
                if not CAPTION_RE.match("".join(s["text"] for s in item["spans"]).strip()):
                    continue
                box = pymupdf.Rect(item["bbox"])
                # Some publishers place the bold figure number in its own PDF
                # text block, with the description beside it on the same baseline.
                for adjacent_lines, adjacent_index in (
                    (b.get("lines", []), j) for b in native for j in range(len(b.get("lines", [])))
                ):
                    adjacent = adjacent_lines[adjacent_index]
                    r = pymupdf.Rect(adjacent["bbox"])
                    if (
                        abs(r.y0 - box.y0) < 0.4 * self.body
                        and 0 <= r.x0 - box.x1 < 2 * self.body
                        and abs(adjacent["spans"][0]["size"] - item["spans"][0]["size"]) < 0.5
                        and not CAPTION_RE.match(
                            "".join(s["text"] for s in adjacent["spans"]).strip()
                        )
                    ):
                        box |= r
                        for tail in adjacent_lines[adjacent_index + 1 :]:
                            tail_rect = pymupdf.Rect(tail["bbox"])
                            if tail_rect.y0 >= r.y0 and _same_column(tail_rect, r):
                                box |= tail_rect
                for continuation in native_lines[i + 1 :]:
                    rect = pymupdf.Rect(continuation["bbox"])
                    if rect.y0 >= box.y0 and _same_column(rect, box):
                        box |= rect
                caption_boxes.append(box)
        if not caption_boxes:
            return groups
        original_groups = groups
        groups = [list(group) for group in groups]
        caption_lanes = {}
        caption_content = {}
        for box in caption_boxes:
            for group in groups:
                chars = [
                    ch
                    for item in group
                    for ch in item.chars
                    if box.contains(_center((ch.x0, ch.y0, ch.x1, ch.y1)))
                ]
                if not chars:
                    continue
                isolated = self._lines(chars, page)
                if not isolated:
                    continue
                caption_lanes[id(isolated[0])] = box
                caption_content[id(isolated[0])] = isolated
                remaining = []
                for item in group:
                    rest = [
                        ch
                        for ch in item.chars
                        if not box.contains(_center((ch.x0, ch.y0, ch.x1, ch.y1)))
                    ]
                    remaining.extend(
                        self._lines(rest, page) if len(rest) != len(item.chars) else [item]
                    )
                group[:] = sorted([*remaining, isolated[0]], key=lambda item: (item.base, item.x0))
        captions = [ln for group in groups for ln in group if CAPTION_RE.match(ln.plain.strip())]
        bounds = page.rect * page.derotation_matrix
        vectors = (
            self._vectors
            if self._vectors is not None
            else _vector_regions(
                page,
                bounds,
                [
                    pymupdf.Rect(ln["bbox"])
                    for block in self._native
                    for ln in block.get("lines", [])
                    if len("".join(s["text"] for s in ln["spans"]).split()) >= 7
                    and ln["bbox"][2] - ln["bbox"][0] > 10 * self.body
                ],
            )
        )
        self._vectors = vectors
        images = [pymupdf.Rect(info["bbox"]) & bounds for info in page.get_image_info()]
        # Native text lines retain vertical labels and keep side-by-side text separate.
        text = [
            (pymupdf.Rect(ln["bbox"]), ln["dir"] == (1.0, 0.0), ln["spans"])
            for block in native
            for ln in block.get("lines", [])
        ]
        figures, labels = {}, []
        previous: list[pymupdf.Rect] = []
        for ln in sorted(captions, key=lambda ln: ln.y0):
            cap = pymupdf.Rect(ln.x0, ln.y0, ln.x1, ln.y1)
            group = next(group for group in groups if any(item is ln for item in group))
            lane = pymupdf.Rect(
                min(item.x0 for item in group), cap.y0, max(item.x1 for item in group), cap.y1
            )
            caption_box = caption_lanes.get(id(ln), cap)
            if any(
                r.x1 < caption_box.x0
                and r.y0 <= cap.y1 + self.body
                and r.y1 >= cap.y0 - self.body
                and (
                    len(" ".join(s["text"] for s in spans).split()) >= 4
                    or (
                        len(" ".join(s["text"] for s in spans).split()) >= 2
                        and re.search(r"[.!?:]$", "".join(s["text"] for s in spans).strip())
                    )
                )
                for r, horizontal, spans in text
                if horizontal
            ):
                lane.x1 = max(caption_box.x1, bounds.x1 - lane.x0)
                lane.x0 = caption_box.x0
            top = max((r.y1 for r in previous if _same_column(r, cap)), default=0)
            previous.append(cap)
            prose = [
                r
                for r, horizontal, spans in text
                if horizontal
                and top <= r.y0
                and r.y1 <= cap.y0
                and _same_column(r, lane)
                and (
                    (
                        r.width > 0.55 * lane.width
                        and len(" ".join(s["text"] for s in spans).split()) >= 6
                    )
                    or (
                        len(" ".join(s["text"] for s in spans).split()) >= 4
                        and re.search(r"[.!?:]$", "".join(s["text"] for s in spans).strip())
                    )
                )
                and max(s["size"] for s in spans) >= 0.9 * self.body
            ]
            candidates = []
            for vector in vectors:
                if vector.y0 < cap.y0 < vector.y1 and vector.y0 >= top:
                    # Compound paths may have invisible endpoints below their painted ink.
                    region = vector & pymupdf.Rect(0, top, bounds.x1, cap.y0 - 2)
                    if trimmed := _trim(page, list(region)):
                        candidates.append(pymupdf.Rect(trimmed))
                else:
                    candidates.append(vector)
            # Text enclosed by a drawing is a diagram label, even if it reads like prose.
            prose = [r for r in prose if not any(v.contains(_center(r)) for v in candidates)]
            for image in images:
                if image.get_area() >= 0.8 * bounds.get_area():
                    continue  # scan or page background
                if image.width > 0.7 * bounds.width and image.y0 < 0.06 * bounds.height:
                    # Chrome-printed books can bake the header rule, figures and equation
                    # marks into one raster. Look for ink inside that object below the body.
                    floor = max(top, 0.06 * bounds.height, *(r.y1 + 2 for r in prose))
                    region = image & pymupdf.Rect(image.x0, floor, image.x1, cap.y0 - 2)
                    if trimmed := _trim(page, list(region)):
                        candidates.append(pymupdf.Rect(trimmed) & region)
                else:
                    candidates.append(image)
            candidates = [
                r
                for r in candidates
                if r.width > 0
                and r.height > 0
                and top <= r.y0
                and r.y1 <= cap.y0 + 1
                and not (
                    r.y0 < 0.08 * bounds.height
                    and r.width > 0.7 * bounds.width
                    and r.height < self.body
                )
                and not any(r.y1 - 1 <= p.y0 and _same_column(r, p) for p in prose)
            ]
            drawing_lane = pymupdf.Rect(lane)
            for r in candidates:
                if r.height >= 10 and _same_column(r, lane):
                    drawing_lane.x0 = min(drawing_lane.x0, r.x0)
                    drawing_lane.x1 = max(drawing_lane.x1, r.x1)
            panels = _cluster_regions(
                [r for r in candidates if _same_column(r, drawing_lane)], 2.5 * self.body
            )
            if not any(r.width >= 12 and r.height >= 10 for r in panels):
                continue
            # A caption anchors the whole illustration, including disconnected panels.
            # The preceding body paragraph, rather than a distance from the last path,
            # bounds the label search. Native lines keep side prose out of the crop.
            floor = max(
                [
                    top,
                    min(item.y0 for item in group),
                    *(r.y1 for r in prose if r.y1 <= panels[0].y0),
                ]
            )
            area = pymupdf.Rect(panels[0])
            for panel in panels[1:]:
                area |= panel
            crop = pymupdf.Rect(area)
            # Display equations outside the drawing's vertical extent are body content;
            # math inside it (legends, ticks) belongs to the illustration.
            equations = [
                pymupdf.Rect(item.x0, item.y0, item.x1, item.y1)
                for item in group
                if item.role == "display"
                and (item.y1 < area.y0 - self.body or item.y0 > area.y1 + self.body)
            ]
            for r, horizontal, _ in text:
                if r.y1 > cap.y0 or r.y0 < floor:
                    continue
                if not _same_column(r, lane) and (
                    horizontal
                    or not (area + (-2 * self.body, 0, 2 * self.body, 0)).contains(_center(r))
                ):
                    continue
                if r in prose or any(eq.contains(_center(r)) for eq in equations):
                    continue
                labels.append(r)
                crop |= r
            labels.append(crop)  # suppress every internal glyph, including long diagram sentences
            figures[id(ln)] = Para(BlockKind.FIGURE, page.number, list(crop & bounds), [])

        if not figures:
            return original_groups
        out = []
        for group in groups:
            lines = []
            for ln in group:
                if fig := figures.get(id(ln)):
                    lines.append(fig)
                    lines.extend(
                        self._paragraphs(page.number, caption_content.get(id(ln), [ln]), page.rect)
                    )
                    continue
                if id(ln) in caption_content:
                    lines.extend(self._paragraphs(page.number, caption_content[id(ln)], page.rect))
                    continue
                # A visual line can contain a label and prose on the same baseline.
                rect = pymupdf.Rect(ln.x0, ln.y0, ln.x1, ln.y1)
                overlap = [r for r in labels if rect.intersects(r)]
                chars = [ch for ch in ln.chars if not any(
                    r.contains(_center((ch.x0, ch.y0, ch.x1, ch.y1))) for r in overlap
                )] if overlap else ln.chars  # fmt: skip
                lines.extend(self._lines(chars, page) if len(chars) < len(ln.chars) else [ln])
            out.append(lines)
        return out

    def _graphics(
        self, page: pymupdf.Page, groups: list[list[Line | Para]]
    ) -> list[list[Line | Para]]:
        """Recognize uncaptioned illustrations and aligned cells before paragraph joining.

        Native lines preserve cells and side prose that share a visual baseline. A
        drawing alone is insufficient: require labels, or a substantial raster.
        Never crop a frame containing body prose (boxed examples and callouts).
        """
        bounds = page.rect * page.derotation_matrix
        native = self._native
        cells = []
        for block in native:
            for line in block.get("lines", []):
                spans = line["spans"]
                value = "".join(s["text"] for s in spans).strip()
                if value:
                    cells.append((pymupdf.Rect(line["bbox"]), value, spans))
        existing = [
            pymupdf.Rect(p.rect)
            for g in groups
            for p in g
            if isinstance(p, Para) and p.kind is BlockKind.FIGURE
        ]

        def prose(cell):
            r, value, spans = cell
            return (
                len(value.split()) >= 7 and r.width > 10 * self.body and not CAPTION_RE.match(value)
            )

        regions = []
        vectors = (
            self._vectors
            if self._vectors is not None
            else _vector_regions(
                page,
                bounds,
                [
                    pymupdf.Rect(ln["bbox"])
                    for block in self._native
                    for ln in block.get("lines", [])
                    if len("".join(s["text"] for s in ln["spans"]).split()) >= 7
                    and ln["bbox"][2] - ln["bbox"][0] > 10 * self.body
                ],
            )
        )
        self._vectors = vectors
        images = [pymupdf.Rect(i["bbox"]) & bounds for i in page.get_image_info()]
        for r in [*vectors, *images]:
            if (
                r.width < 2 * self.body
                or r.height < 1.2 * self.body
                or r.get_area() > 0.65 * bounds.get_area()
                or any(e.contains(_center(r)) for e in existing)
            ):
                continue
            inside = [c for c in cells if r.contains(_center(c[0]))]
            if any(prose(c) for c in inside):
                continue
            raster = any(r == im for im in images)
            near = r + (-self.body, -self.body, self.body, self.body)
            adjacent = (
                not raster
                and not inside
                and any(
                    near.intersects(c[0])
                    and (c[0].width < 6 * self.body or near.contains(_center(c[0])))
                    and not prose(c)
                    and not CAPTION_RE.match(c[1])
                    for c in cells
                )
            )
            if not raster and not inside and not adjacent:
                # A nearby caption can anchor a drawing without internal labels.
                if not any(
                    CAPTION_RE.match(v)
                    and _same_column(r, cr)
                    and 0 <= r.y0 - cr.y1 < 3 * self.body
                    for cr, v, _ in cells
                ):
                    continue
            crop = pymupdf.Rect(r)
            for cr, value, spans in cells:
                if (
                    near.intersects(cr)
                    and (cr.width < 6 * self.body or near.contains(_center(cr)))
                    and not prose((cr, value, spans))
                    and not CAPTION_RE.match(value)
                ):
                    crop |= cr
            regions.append(crop)

        # Borderless tables: >=3 rows, >=3 short cells with repeated x positions.
        rows = []
        for cell in sorted(cells, key=lambda c: (c[0].y0, c[0].x0)):
            if rows and abs(cell[0].y0 - rows[-1][0][0].y0) < 0.45 * self.body:
                rows[-1].append(cell)
            else:
                rows.append([cell])
        run = []

        def flush():
            if len(run) >= 3:
                r = pymupdf.Rect(run[0][0][0])
                for row in run:
                    for cr, _, _ in row:
                        r |= cr
                if not any(e.intersects(r) for e in [*existing, *regions]):
                    regions.append(r)
            run.clear()

        for row in rows:
            mathematical = any(
                re.search(r"[=≈≃]", value)
                and any(_math_font(s["font"]) or "Italic" in s["font"] for s in spans)
                for _, value, spans in row
            )
            short = (
                not mathematical
                and len(row) >= 3
                and all(len(v.split()) <= 5 and not re.search(r"[.!?]$", v) for _, v, _ in row)
            )
            fonts = [s["font"] for _, _, spans in row for s in spans if s["text"].strip()]
            # code lines are monospace throughout; a monospace row with math cells is a table
            mono = bool(fonts) and all(_code_font(f) for f in fonts)
            aligned = not run or (
                row[0][0].y0 - run[-1][0][0].y0 < 2.8 * self.spacing
                and sum(any(abs(c[0].x0 - old[0].x0) < self.body for old in run[-1]) for c in row)
                >= 3
            )
            if not short or mono or not aligned:
                flush()
            if short and not mono:
                run.append(row)
        flush()
        regions = _cluster_regions(regions, 2)
        # Adjacent panels (including table + diagram) share one crop. Require a
        # substantial vertical overlap and an empty prose corridor between them.
        for i in range(len(regions) - 1, -1, -1):
            r = regions[i]
            for j in range(i):
                other = regions[j]
                overlap = min(r.y1, other.y1) - max(r.y0, other.y0)
                gap = max(r.x0, other.x0) - min(r.x1, other.x1)
                union = r | other
                if (
                    0 <= gap < 3 * self.body
                    and overlap > 0.5 * min(r.height, other.height)
                    and not any(prose(c) and union.contains(_center(c[0])) for c in cells)
                ):
                    regions[j] = union
                    regions.pop(i)
                    break
        if not regions:
            return groups
        out = []
        emitted = set()
        for group in groups:
            result = []
            for item in group:
                if isinstance(item, Para):
                    result.append(item)
                    continue
                removed = [
                    k
                    for k, r in enumerate(regions)
                    if any(r.contains(_center((c.x0, c.y0, c.x1, c.y1))) for c in item.chars)
                ]
                rest = [
                    c
                    for c in item.chars
                    if not any(
                        regions[k].contains(_center((c.x0, c.y0, c.x1, c.y1))) for k in removed
                    )
                ]
                for k in removed:
                    if k not in emitted:
                        result.append(Para(BlockKind.FIGURE, page.number, list(regions[k]), []))
                        emitted.add(k)
                result.extend(self._lines(rest, page) if removed else [item])
            out.append(result)
        # Rasters may have no text glyph at all. Insert by vertical position in the
        # overlapping column, keeping the established column reading order.
        for k, r in enumerate(regions):
            if k in emitted:
                continue
            group = next(
                (
                    g
                    for g in out
                    if any(
                        _same_column(
                            r,
                            pymupdf.Rect(i.rect)
                            if isinstance(i, Para)
                            else pymupdf.Rect(i.x0, i.y0, i.x1, i.y1),
                        )
                        for i in g
                    )
                ),
                out[0] if out else None,
            )
            if group is not None:
                pos = next(
                    (
                        j
                        for j, i in enumerate(group)
                        if (i.rect[1] if isinstance(i, Para) else i.y0) > r.y0
                    ),
                    len(group),
                )
                group.insert(pos, Para(BlockKind.FIGURE, page.number, list(r), []))
        return out

    def _join_pages(self, paras: list[Para]) -> list[Para]:
        """Rejoin interrupted prose in reading order; equations remain context boundaries."""
        out: list[Para] = []
        candidate: Para | None = None
        for p in paras:
            caption = bool(p.first and CAPTION_RE.match(p.first.plain.strip()))
            note = bool(p.first and p.first.role == "footnote")
            if p.kind is BlockKind.FIGURE or caption or note:
                out.append(p)
                continue
            prev = candidate
            if p.kind is BlockKind.TEXT and prev and prev.last and p.first:
                a, b = prev.last, p.first
                same_page = p.page == prev.page
                same_lane = _same_column(pymupdf.Rect(prev.rect), pymupdf.Rect(p.rect))
                flow = (same_page and (same_lane or b.base < a.base)) or p.page == prev.page + 1
                continuation = _first_char(p.segs).islower() or (
                    b.x0 <= (prev.body_x if prev.body_x >= 0 else a.x0) + 2
                    and same_lane
                    and not _first_char(p.segs).isdigit()
                    and (
                        not same_page
                        or b.base < a.base
                        or b.base - a.base < 1.6 * self.spacing
                        or out[-1] is not prev
                    )
                )
                if (
                    flow
                    and continuation
                    and _last_char(prev.segs) not in ".?!:"
                    and not p.first.plain.lstrip().startswith(BULLET)
                    and abs(a.size - b.size) <= 0.12 * a.size
                ):
                    prev.segs = _join(prev.segs, p.segs, self.hyphenated, BlockKind.TEXT)
                    if same_page:
                        prev.rect = _union(prev.rect, p.rect)
                    # Geometry stays on the original page; line/page track the flow's tail.
                    prev.last = p.last
                    continue
            out.append(p)
            candidate = p if p.kind is BlockKind.TEXT else None
        return out


def _same_column(a: pymupdf.Rect, b: pymupdf.Rect) -> bool:
    return min(a.x1, b.x1) - max(a.x0, b.x0) > 0.5 * min(a.width, b.width)


def _cluster_regions(rects: list[pymupdf.Rect], gap: float) -> list[pymupdf.Rect]:
    """Group paths or panels whose bounding boxes touch within gap points."""
    regions = []
    while rects:
        region = rects.pop()
        while True:
            near = region + (-gap, -gap, gap, gap)
            remaining = []
            for r in rects:
                if near.intersects(r):
                    region |= r
                else:
                    remaining.append(r)
            if len(remaining) == len(rects):
                break
            rects = remaining
        regions.append(region)
    return sorted(regions, key=lambda r: r.y1)


def _vector_regions(
    page: pymupdf.Page, bounds: pymupdf.Rect, prose: list[pymupdf.Rect] = ()
) -> list[pymupdf.Rect]:
    paths = []
    min_prose_width = min((r.width for r in prose), default=bounds.width)
    clips: list[tuple[int, pymupdf.Rect]] = []
    for drawing in page.get_drawings(extended=True):
        level = drawing["level"]
        while clips and clips[-1][0] >= level:
            clips.pop()
        clip = clips[-1][1] if clips else bounds
        if drawing["type"] == "clip":
            clips.append((level, clip & drawing["scissor"]))
        elif drawing["type"] in {"s", "f", "fs"}:
            # White fills with no stroke are invisible (page-number backgrounds, masks).
            if drawing.get("color") is None and all(
                v > 0.97 for v in (drawing.get("fill") or (0,))
            ):
                continue
            half = (drawing["width"] or 0) / 2
            r = (drawing["rect"] + (-half, -half, half, half)) & clip
            # Enclosing callout backgrounds must not connect every path inside
            # them. One long diagram label is insufficient evidence of body prose.
            if drawing.get("fill") is not None and r.height > 40 and r.width >= min_prose_width:
                enclosed = [text.y0 for text in prose if r.contains(text)]
                if enclosed and max(enclosed) - min(enclosed) > 6:
                    continue
            if 0 < r.get_area() < 0.8 * bounds.get_area():
                paths.append(r)
    return _cluster_regions(paths, 3)


ALGO_CAPTION = re.compile(r"Algorithm \d+(\.\d+)*\b")
ALGO_GAP = 14  # pt: paragraphs inside an algorithm sit closer than the space after it
ALGO_LINE = re.compile(
    r"\b(Input|Output|Require|Ensure|Algorithm parameters?):|\bLoop\b[^.:]{0,40}:"
)


def _algorithms(page: pymupdf.Page, paras: list[Para]) -> list[Para]:
    """Pseudo-code becomes one FIGURE block: a crop keeps its layout and nothing in it is translated.

    Two layouts: a framed box with Input:/Loop lines (Sutton & Barto), or an "Algorithm N.M"
    caption between horizontal rules with the body down to the next rule (Goodfellow et al.).
    """
    text = ["".join(seg[1] for seg in p.segs).strip() for p in paras]
    if not any(ALGO_CAPTION.match(t) or ALGO_LINE.search(t) for t in text):
        return paras
    width = page.rect.width
    boxes, rules = [], []
    for d in page.get_drawings():  # boxes may be rounded, filled paths: use the path's bounds
        r = d["rect"]
        if r.width > 0.5 * width and r.get_area() < 0.5 * page.rect.get_area():  # not a background
            (rules if r.height < 2 else boxes).append(r)
    regions = []
    for box in boxes:
        inside = [t for p, t in zip(paras, text, strict=True) if box.contains(_center(p.rect))]
        if any(ALGO_LINE.search(t) for t in inside):
            regions.append(box)
    for p, t in zip(paras, text, strict=True):
        if not (caption := ALGO_CAPTION.match(t)):
            continue
        below = sorted(r.y1 for r in rules if r.y0 > p.rect[1])
        above = [r.y0 for r in rules if r.y0 <= p.rect[1] + 2]
        if below:
            bottom = below[1] if len(below) > 1 else below[0]
            regions.append(
                pymupdf.Rect(p.rect[0], max(above, default=p.rect[1]), p.rect[2], bottom)
            )
        else:  # rules not drawn as vectors (page images): the body runs to the first wide gap
            k = paras.index(p)
            last = k
            for j in range(k + 1, len(paras)):
                q = paras[j]
                if q.kind is BlockKind.HEADING or q.rect[1] - paras[last].rect[3] > ALGO_GAP:
                    break
                last = j
            bold = p.first and any(ch.bold for ch in p.first.chars[: caption.end()])
            if not bold and not any(ALGO_LINE.search(t) for t in text[k + 1 : last + 1]):
                continue  # prose that starts with an algorithm reference
            right = max(q.rect[2] for q in paras[k : last + 1])
            regions.append(pymupdf.Rect(p.rect[0], p.rect[1], right, paras[last].rect[3]))
    if not regions:
        return paras
    out: list[Para] = []
    emitted: set[int] = set()
    for p in paras:
        if p.kind is BlockKind.FIGURE:
            out.append(p)
            continue
        k = next((k for k, r in enumerate(regions) if r.contains(_center(p.rect))), None)
        if k is None:
            out.append(p)
        elif k not in emitted:
            emitted.add(k)
            if rect := _trim(page, list(regions[k])):
                out.append(Para(BlockKind.FIGURE, p.page, rect, []))
    return out


def _center(r) -> pymupdf.Point:
    return pymupdf.Point((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)


def _assign_sections(blocks: list[Block], toc: list) -> None:
    """Give each block its TOC path, so a reader who jumps mid-book still has the topic (docs/04 S1.10).

    A TOC entry starts at the heading on its page that carries its title, else at the top of that
    page. Without an embedded TOC, the nearest heading above names the section.
    """
    key = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())  # noqa: E731
    starts: list[tuple[int, int, str]] = []  # (block index, level, title)
    for level, title, page1, *_ in toc:
        on_page = [b for b in blocks if b.page == page1 - 1]
        k = key(title)
        heads = [b for b in on_page if b.kind is BlockKind.HEADING]
        head = next((b for b in heads if k and k in key(b.text)), None)
        if head is None and (num := re.match(r"\d+(?:\.\d+)*\b", title.strip())):
            # TOCs often shorten titles ("6.1 Example: XOR" for "6.1 Example: Learning XOR")
            head = next(
                (b for b in heads if re.match(rf"{re.escape(num.group())}\b", b.text)), None
            )
        start = head or (on_page[0] if on_page else None)
        if start is not None:
            starts.append((start.index, level, title.strip()))
    starts.sort(key=lambda s: s[0])
    path: list[tuple[int, str]] = []
    nxt = 0
    section = ""
    for b in blocks:
        if starts:
            while nxt < len(starts) and starts[nxt][0] <= b.index:
                _, level, title = starts[nxt]
                path = [p for p in path if p[0] < level] + [(level, title)]
                nxt += 1
            section = " > ".join(t for _, t in path[-3:])
        elif b.kind is BlockKind.HEADING:
            section = re.sub(r"<[mcr]\d+/>", "", b.text).strip()[:120]
        b.section = section


def _italic_var(chars: list[Ch], i: int) -> bool:
    """A lone italic letter in upright text (Times/Word books) is a variable like x."""
    c = chars[i]
    if not (c.italic and c.c.isascii() and c.c.isalpha()):
        return False
    if (i > 0 and chars[i - 1].c.isalnum()) or (i + 1 < len(chars) and chars[i + 1].c.isalnum()):
        return False  # part of a word

    def near(r: range) -> Ch | None:
        return next((chars[k] for k in r if not chars[k].c.isspace()), None)

    # a lone italic letter inside an italic phrase is emphasis, not math
    sides = (near(range(i - 1, -1, -1)), near(range(i + 1, len(chars))))
    return not any(n and n.italic and n.c.isalpha() for n in sides)


# TeX glyph names (OML/OMS) that MuPDF's own table misses
GLYPHS = dict(
    zip(
        "alpha beta gamma delta epsilon epsilon1 zeta eta theta theta1 iota kappa lambda mu nu xi pi pi1 "
        "rho rho1 sigma sigma1 tau upsilon phi phi1 chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma "
        "Upsilon Phi Psi Omega partialdiff".split(),
        "αβγδϵεζηθϑικλμνξπϖρϱσςτυϕφχψωΓΔΘΛΞΠΣΥΦΨΩ∂",
        strict=True,
    )
) | {
    "minus": "−", "periodcentered": "·", "multiply": "×", "asteriskmath": "∗", "divide": "÷",
    "plusminus": "±", "minusplus": "∓", "circleplus": "⊕", "circlemultiply": "⊗", "circledot": "⊙",
    "openbullet": "∘", "bullet": "•", "equivalence": "≡", "reflexsubset": "⊆", "reflexsuperset": "⊇",
    "lessequal": "≤", "greaterequal": "≥", "similar": "∼", "approxequal": "≈", "propersubset": "⊂",
    "propersuperset": "⊃", "lessmuch": "≪", "greatermuch": "≫", "arrowleft": "←", "arrowright": "→",
    "arrowup": "↑", "arrowdown": "↓", "arrowboth": "↔", "arrowdblleft": "⇐", "arrowdblright": "⇒",
    "arrowdblboth": "⇔", "proportional": "∝", "prime": "′", "infinity": "∞", "element": "∈",
    "owner": "∋", "negationslash": "̸", "mapsto": "↦", "universal": "∀", "existential": "∃",
    "logicalnot": "¬", "emptyset": "∅", "union": "∪", "intersection": "∩", "logicaland": "∧",
    "logicalor": "∨", "floorleft": "⌊", "floorright": "⌋", "ceilingleft": "⌈", "ceilingright": "⌉",
    "angbracketleft": "⟨", "angbracketright": "⟩", "bar": "|", "bardbl": "∥", "radical": "√",
    "nabla": "∇", "integral": "∫", "perpendicular": "⊥", "latticetop": "⊤", "turnstileleft": "⊢",
    "star": "⋆", "squiggleright": "⇝", "parenleft": "(", "parenright": ")", "bracketleft": "[",
    "bracketright": "]", "braceleft": "{", "braceright": "}", "summation": "∑", "product": "∏",
    "vextendsingle": "|", "vextenddouble": "∥",
    "square": "□", "ff": "ff", "ffi": "ffi", "ffl": "ffl", "fi": "fi", "fl": "fl",  # body text ligatures
}  # fmt: skip
CMEX_SIZE = re.compile(r"(?:big|Big|bigg|Bigg|tp|mid|bt|display|text)$")


# Advent 3B2's math faces use misleading Latin glyph names, not a Symbol encoding.
# These substitutions were checked against rendered glyphs; never apply to body fonts.
ADVENT_MATH = {
    "AdvP4C4E74": {
        "ð": "(",
        "Þ": ")",
        "j": "|",
        "¼": "=",
        "þ": "+",
        "\x01": "×",
        "\x08": "×",
        "✓": "×",
        "\x11": "×",
        "\x02": "∗",
        "\x03": "→",
        "\x05": "−",
        "\x10": "−",
        "\\": "≤",
        "½": "≥",
        "f": "{",
        "g": "}",
        "!": "⇒",
        "\x0e": "∩",
        "\t": "∪",
        "2": "∈",
        "6": "∉",
        "\x0f": "⊂",
        "k": "∥",
    },
    "AdvP4C4E51": {
        ":": ".",
        ";": ",",
        "\x01": "θ",
        "\x03": "µ",
        "\x05": "α",
        "\x06": "ρ",
        "\x07": "λ",
        "\x08": "β",
        "\x0b": "ϕ",
        "@": "∂",
    },
    "AdvP4C4E46": {
        "X": "∑",
        "Z": "∫",
        "Y": "∏",
        "\x01": "∫",
        "\x02": "∫",
        "8": "(",
        "<": "{",
        ":": "}",
        "6": "|",
        "7": "|",
    },
    "AdvP4C4E59": {"\x02": "Δ", "\x05": "Δ", "\x03": "Π", ";": ";"},
}


def _advent_fixes(font: str) -> dict[str, str]:
    return ADVENT_MATH.get(font, {})


def _attach_prose_markers(chars: list[Ch]) -> None:
    """Attach raised footnote/affiliation markers to an adjacent prose word before column finding.

    Native PDF lines retain the word/marker relationship that baseline grouping loses.
    An exponent next to a one-letter variable does not meet this rule.
    """
    if not chars:
        return
    plain = "".join(c.c for c in chars)
    for match in re.finditer(r"[0-9,*∗†‡]+", plain):
        run = chars[match.start() : match.end()]
        before = re.search(r"[A-Za-z]{2,}$", plain[: match.start()].rstrip())
        after = re.match(r"[A-Za-z]{2,}", plain[match.end() :].lstrip())
        if before:
            k = len(plain[: match.start()].rstrip()) - 1
        elif after and not (
            match.start()
            and (plain[match.start() - 1].isalpha() or plain[match.start() - 1] in ")]}")
        ):
            k = match.end() + len(plain[match.end() :]) - len(plain[match.end() :].lstrip())
        else:
            continue
        neighbor = chars[k]
        if _math_font(neighbor.font) or neighbor.font in ADVENT_MATH or neighbor.italic:
            continue
        if all(c.size < 0.8 * neighbor.size and c.base <= neighbor.base for c in run):
            for c in run:
                c.prose_marker = True
                c.original_base = c.base
                c.base = neighbor.base


def _glyph_fixes(encoding: str, cmap: str) -> dict[str, str]:
    """Wrong char -> right char for a font whose ToUnicode contradicts its /Differences glyph names.

    Some Mac TeX PDFs (RLbook2020) map theta to a check mark and pi to an arrow in ToUnicode,
    while the glyph names are right.
    """
    names: dict[int, str] = {}
    m = re.search(r"/Differences\s*\[(.*?)\]", encoding, re.S)
    code = 0
    for tok in re.findall(r"\d+|/[^\s/\[\]]+", m.group(1) if m else ""):
        if tok[0] == "/":
            names[code] = tok[1:]
            code += 1
        else:
            code = int(tok)
    uni: dict[int, int] = {}
    hexes = r"<([0-9a-fA-F]+)>"
    for sec in re.findall(r"beginbfrange(.*?)endbfrange", cmap, re.S):
        for lo, hi, dst in re.findall(rf"{hexes}\s*{hexes}\s*{hexes}", sec):
            for k in range(int(lo, 16), int(hi, 16) + 1):
                uni[k] = int(dst, 16) + k - int(lo, 16)
    for sec in re.findall(r"beginbfchar(.*?)endbfchar", cmap, re.S):
        for src, dst in re.findall(rf"{hexes}\s*{hexes}", sec):
            uni[int(src, 16)] = int(dst, 16)
    fixes = {}
    for k, name in names.items():
        right, wrong = GLYPHS.get(name) or GLYPHS.get(CMEX_SIZE.sub("", name)), uni.get(k)
        # 0: MuPDF falls back to the glyph name; a space must stay a space (RL CMSY maps arrowleft to it)
        if right and wrong == 0:
            fixes["\0" + chr(k)] = right  # MuPDF exposes the character code for unmapped glyphs
        if right and wrong and not chr(wrong).isspace() and chr(wrong) != right:
            fixes[chr(wrong)] = right
    return fixes


def _page_fixes(
    page: pymupdf.Page, seen: dict[int, tuple[str, dict[str, str]]]
) -> dict[str, dict[str, str]]:
    """Per base font name on this page: wrong char -> right char (fonts cached by xref in `seen`)."""
    doc, out = page.parent, {}
    for xref, *_rest in page.get_fonts():
        if xref not in seen:
            enc, tu = doc.xref_get_key(xref, "Encoding"), doc.xref_get_key(xref, "ToUnicode")
            name = doc.xref_get_key(xref, "BaseFont")[1].lstrip("/").split("+")[-1]
            if enc[0] == "xref":
                enc = ("dict", doc.xref_object(int(enc[1].split()[0])))
            fixes = dict(_advent_fixes(name))
            if "Differences" in enc[1] and tu[0] == "xref":
                try:
                    cmap = doc.xref_stream(int(tu[1].split()[0])).decode("latin-1")
                    fixes.update(_glyph_fixes(enc[1], cmap))
                except (ValueError, RuntimeError):
                    pass  # unreadable map: keep MuPDF's text
            seen[xref] = (name, fixes)
        name, fixes = seen[xref]
        if fixes:
            out.setdefault(name, {}).update(fixes)
    return out


def _chars(page: pymupdf.Page, seen: dict | None = None) -> list[Ch]:
    flags = pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_LIGATURES
    fixes = _page_fixes(page, {} if seen is None else seen)
    out = []
    unknown = set()
    precise = any(
        font.startswith("CMEX") or any(k.startswith("\0") for k in mapping)
        for font, mapping in fixes.items()
    )
    if precise:
        flags |= pymupdf.TEXT_ACCURATE_BBOXES
        unknown = {
            tuple(ch[2]) for span in page.get_texttrace() for ch in span["chars"] if ch[0] == 65533
        }
    for b in page.get_text("rawdict", flags=flags)["blocks"]:
        for ln in b.get("lines", []):
            if ln["dir"] != (1.0, 0.0):
                continue  # rotated text: axis labels
            start = len(out)
            for s in ln["spans"]:
                font = s["font"].split("+")[-1]
                bold = bool(s["flags"] & 16) or "Bold" in font
                italic = (
                    font == "AdvP9794"
                    or bool(s["flags"] & 2)
                    or bool(re.search(r"italic|oblique", font, re.I))
                )
                prev = None
                for ch in s["chars"]:
                    x0, y0, x1, y1 = ch["bbox"]
                    if prev is not None and x1 - x0 < 0.01:  # 2nd glyph of an expanded ligature
                        x0 = prev.x0 + 0.01
                    mapping = fixes.get(font, {})
                    key = "\0" + ch["c"] if tuple(ch["origin"]) in unknown else ch["c"]
                    c = _pua(mapping.get(key, ch["c"]), font)
                    if not c.isascii():
                        c = unicodedata.normalize("NFC", c)
                    base = ch["origin"][1]
                    if font.startswith("CMEX"):
                        if precise:
                            base = (y0 + y1) / 2 + 0.25 * s["size"]
                        else:
                            base += 0.75 * s["size"]
                    elif precise:
                        y0 = base - s["ascender"] * s["size"]
                        y1 = base - s["descender"] * s["size"]
                    lig = prev is not None and x1 - ch["bbox"][0] < 0.01
                    w = (x1 - x0) / len(
                        c
                    )  # a ligature fixed by glyph name ("ff"): one Ch per letter
                    for k, letter in enumerate(c):
                        prev = Ch(letter, font, s["size"], bold, x0 + k * w, y0, x0 + (k + 1) * w,
                                  y1, base, lig=lig, italic=italic)  # fmt: skip
                        out.append(prev)
            _attach_prose_markers(out[start:])
    return out


def _glyph_y_bounds(page: pymupdf.Page) -> dict[tuple[float, float], tuple[float, float]]:
    """Match visible glyph heights to layout glyphs by position, without changing line grouping."""
    accurate = getattr(pymupdf, "TEXT_ACCURATE_BBOXES", 0)
    if not accurate:
        return {}
    flags = pymupdf.TEXTFLAGS_RAWDICT | accurate
    flags &= ~(pymupdf.TEXT_PRESERVE_IMAGES | pymupdf.TEXT_PRESERVE_LIGATURES)
    bounds = {}
    for block in page.get_text("rawdict", flags=flags)["blocks"]:
        for line in block.get("lines", []):
            if line["dir"] != (1.0, 0.0):
                continue
            for span in line["spans"]:
                # Match the baseline adjustment for tall TeX brackets in _chars.
                font = span["font"].split("+")[-1]
                shift = 0.75 * span["size"] if font.startswith("CMEX") else 0
                for ch in span["chars"]:
                    x0, y0, _, y1 = ch["bbox"]
                    if y0 < y1 and not ch["c"].isspace():
                        bounds[x0, ch["origin"][1] + shift] = (y0, y1)
    return bounds


def _fit_display_math(
    page: pymupdf.Page, paras: list[Para], lines: list[Line], furniture: list[Line]
) -> None:
    displays = [p for p in paras if p.kind is BlockKind.DISPLAY_MATH]
    if not displays:
        return
    # Short non-display runs can be fraction parts or equation numbers. Keep their
    # surrounding area unless the neighboring line looks like prose or page furniture.
    neighbors = list(furniture)
    for ln in lines:
        if ln.role == "display":
            continue
        text = "".join(c.c if c.kind == "T" else " " for c in ln.chars)
        words = re.findall(r"[^\W\d_]{2,}", text)
        if (
            sum(word.islower() for word in words) >= 2
            or CJK.search(text)
            or (ln.role in ("heading", "heading-cont", "code") and len(words) >= 2)
        ):
            neighbors.append(ln)
    glyphs = None

    def ink(ln: Line, x0: float, x1: float) -> list[tuple[float, float]]:
        return [
            glyphs.get((c.x0, c.base), (c.y0, c.y1))
            for c in ln.chars if x0 < c.x1 and c.x0 < x1 and not c.c.isspace()
        ]  # fmt: skip

    for para in displays:
        x0, y0, x1, y1 = pymupdf.Rect(para.rect) + (-4, -4, 4, 4)
        nearby = [ln for ln in neighbors if ln.x0 < x1 and x0 < ln.x1 and ln.y0 < y1 and y0 < ln.y1]
        if nearby:
            if glyphs is None:
                glyphs = _glyph_y_bounds(page)

            equation = [
                extent
                for ln in lines
                if ln.role == "display" and para.first.base <= ln.base <= para.last.base
                for extent in ink(ln, x0, x1)
            ]
            math_top = min((top for top, _ in equation), default=para.rect[1])
            math_bottom = max((bottom for _, bottom in equation), default=para.rect[3])
            for ln in nearby:
                extents = ink(ln, x0, x1)
                if extents and ln.base < para.first.base:
                    text_bottom = max(bottom for _, bottom in extents)
                    y0 = max(y0, min(math_top - 0.5, text_bottom + 0.5))
                elif extents and ln.base > para.last.base:
                    text_top = min(top for top, _ in extents)
                    y1 = min(y1, max(math_bottom + 0.5, text_top - 0.5))
        para.rect = [x0, y0, x1, y1]


# TeX fonts without a Unicode map come out as U+E000 + code point of the TeX encoding
PUA = {
    "CMSY": {0x00: "−", 0x01: "·", 0x02: "×", 0x03: "∗", 0x06: "±", 0x08: "⊕", 0x0A: "⊗",
             0x0C: "⊙", 0x0E: "∘", 0x0F: "•", 0x14: "≤", 0x15: "≥", 0x18: "∼", 0x19: "≈",
             0x20: "←", 0x21: "→", 0x30: "′", 0x31: "∞", 0x32: "∈", 0x3E: "⊤", 0x3F: "⊥",
             0x5B: "∪", 0x5C: "∩", 0x66: "{", 0x67: "}", 0x6A: "|", 0x6B: "∥"},
    "CMMI": {0x0F: "ϵ", 0x22: "ε", 0x27: "φ", 0x60: "ℓ"},
    "CMEX": {0x00: "(", 0x01: ")", 0x02: "[", 0x03: "]", 0x08: "{", 0x09: "}", 0x10: "(",
             0x11: ")", 0x12: "(", 0x13: ")", 0x14: "[", 0x15: "]", 0x1A: "{", 0x1B: "}",
             0x20: "(", 0x21: ")", 0x50: "∑", 0x51: "∏", 0x52: "∫", 0x58: "∑", 0x59: "∏",
             0x5A: "∫", 0x68: "[", 0x69: "]", 0x6E: "{", 0x6F: "}"},
}  # fmt: skip


def _pua(c: str, font: str) -> str:
    code = ord(c) - 0xE000 if len(c) == 1 else -1  # "ff": a ligature fixed by glyph name
    if not 0 <= code <= 0xFF:
        return c  # incl. U+F8xx pieces of tall delimiters: dropped later as unmapped
    family = next((f for f in PUA if font.upper().startswith(f)), None)
    return PUA[family].get(code, c) if family else c


def _trim(page: pymupdf.Page, rect: list[float]) -> list[float] | None:
    """Find the inked rows in a composite raster or an algorithm region."""
    clip = pymupdf.Rect(rect) & (page.rect * page.derotation_matrix)
    if clip.is_empty:
        return None
    pix = page.get_pixmap(
        clip=clip * page.rotation_matrix,
        matrix=pymupdf.Matrix(48 / 72, 48 / 72).prerotate(-page.rotation),
        colorspace=pymupdf.csGRAY,
    )
    samples = pix.samples
    inked = [i for i in range(pix.height)
             if min(samples[i * pix.stride : (i + 1) * pix.stride]) < 200]  # fmt: skip
    if not inked:
        return None
    scale = clip.height / pix.height
    return [rect[0], clip.y0 + inked[0] * scale - 2, rect[2], clip.y0 + (inked[-1] + 1) * scale + 2]


def _dedupe(chars: list[Ch]) -> list[Ch]:
    out: list[Ch] = []
    for c in chars:
        if (
            out
            and not c.lig
            and c.c == out[-1].c
            and abs(c.x0 - out[-1].x0) < 0.5
            and abs(c.base - out[-1].base) < 0.5
        ):
            continue  # glyph drawn twice (fake bold)
        out.append(c)
    # Chrome draws "_" of code identifiers as a separate glyph on top of a space
    unders = [c for c in out if c.c == "_"]
    out = [
        c for c in out
        if not (c.c == " " and any(u.x0 < (c.x0 + c.x1) / 2 < u.x1 + 1 for u in unders))
    ]  # fmt: skip
    spaced: list[Ch] = []
    for c in out:  # Chrome-split fragments carry no space glyph between them
        p = spaced[-1] if spaced else None
        if p and not (p.c.isspace() or c.c.isspace()) and c.x0 - p.x1 > 0.25 * max(p.size, c.size):
            spaced.append(Ch(" ", p.font, p.size, p.bold, p.x1, p.y0, c.x0, p.y1, p.base))
        spaced.append(c)
    return spaced


def _is_script(c: Ch, ln: Line) -> bool:
    return c.size < 0.8 * ln.size and abs(ln.base - c.base) > 0.12 * ln.size


PAGE_NO = re.compile(r"\d{1,4}|[ivxlc]{1,6}")


def _columns(chars: list[Ch], rect: pymupdf.Rect, body: float) -> list[list[Ch]]:
    """Reading order of a two-column page: full-width rows (title, wide figures) stay in place, and between
    them the left column is read before the right one. A one-column page comes back as one group."""
    rows: list[list[Ch]] = []
    for c in sorted(chars, key=lambda c: c.base):
        if rows and c.base - rows[-1][0].base <= 0.35 * body:
            rows[-1].append(c)
        else:
            rows.append([c])
    ink = [c for c in chars if not c.c.isspace()]
    if len(rows) < 10 or not ink:
        return [chars]

    def spans(row: list[Ch]) -> list[tuple[float, float]]:
        # glyphs separated by less than a word gap form one span: g crosses the row iff inside a span
        out: list[list[float]] = []
        for c in sorted(row, key=lambda c: c.x0):
            if out and c.x0 - out[-1][1] < 0.6 * body:
                out[-1][1] = max(out[-1][1], c.x1)
            else:
                out.append([c.x0, c.x1])
        return [(a, b) for a, b in out]

    def crosses(sp: list[tuple[float, float]], g: float) -> bool:
        return any(a < g < b for a, b in sp)

    row_spans = [spans(r) for r in rows]
    w = rect.width
    g = min(
        (x for x in range(int(0.35 * w), int(0.65 * w), 2)),
        key=lambda x: sum(crosses(sp, x) for sp in row_spans),
    )
    full = [crosses(sp, g) for sp in row_spans]
    n_left = sum((c.x0 + c.x1) / 2 < g for c in ink)
    if sum(full) > 0.3 * len(rows) or not 0.25 * len(ink) <= n_left <= 0.75 * len(ink):
        return [chars]
    # both sides must be mostly full text lines: display equations or figure labels are short fragments
    x_min, x_max = min(c.x0 for c in ink), max(c.x1 for c in ink)
    for side, width in ((lambda c: c.x1 <= g, g - x_min), (lambda c: c.x0 >= g, x_max - g)):
        parts = [
            [c for c in r if side(c) and not c.c.isspace()]
            for r, f in zip(rows, full, strict=True)
            if not f
        ]
        parts = [q for q in parts if q]
        long = sum(max(c.x1 for c in q) - min(c.x0 for c in q) >= 0.6 * width for q in parts)
        if long < 5 or long < 0.4 * len(parts):
            return [chars]
    groups: list[list[Ch]] = []
    left: list[Ch] = []
    right: list[Ch] = []
    wide_run: list[
        Ch
    ] = []  # consecutive full-width rows read as one stretch (a title, a wide caption)
    for row, wide in zip(rows, full, strict=True):
        if wide:
            groups += [x for x in (left, right) if x]
            left, right = [], []
            wide_run += row
        else:
            if wide_run:
                groups.append(wide_run)
                wide_run = []
            for c in row:
                (left if (c.x0 + c.x1) / 2 < g else right).append(c)
    groups += [x for x in (wide_run, left, right) if x]
    return groups


def _page_number_apart(ln: Line, body: float) -> bool:
    """A page number at one end, set apart by much more than a word space (not a sentence's "6")."""
    ink = [c for c in ln.chars if not c.c.isspace()]
    if len(ink) < 4:
        return False
    gaps = [(b.x0 - a.x1, i) for i, (a, b) in enumerate(itertools.pairwise(ink), 1)]
    gap, i = max(gaps)
    left, right = "".join(c.c for c in ink[:i]), "".join(c.c for c in ink[i:])
    return gap > 1.5 * body and bool(PAGE_NO.fullmatch(left) or PAGE_NO.fullmatch(right))


def _is_furniture(ln: Line, rect: pymupdf.Rect, body: float) -> bool:
    """Running header (top 6% of the page, smaller than body) and page numbers."""
    text = ln.plain.strip()
    if ln.y1 < 0.06 * rect.height and ln.size < 0.95 * body:
        return True
    # body-size header/footer with the page number at one end: "104 Chapter 5: …", "2.5. 自动微分 73"
    edge = ln.y1 < 0.09 * rect.height or ln.y0 > 0.91 * rect.height
    if edge and ln.size < 1.15 * body and _page_number_apart(ln, body):
        return True
    # 3B2 books set uppercase running titles with a compact page-number gap.
    if edge and text.isupper() and re.search(r"(?:^\d+\s|\s\d+$)", text):
        return True
    return ln.y0 > 0.8 * rect.height and re.fullmatch(r"\d+|[ivxlc]+", text) is not None


def _line_spacing(page_lines: list[list[Line]], body: float) -> float:
    gaps = [
        b.base - a.base
        for lines in page_lines
        for a, b in zip(lines, lines[1:], strict=False)
        if a.role == b.role == "text" and 0.8 * body < b.base - a.base < 2 * body
    ]
    return statistics.median(gaps) if gaps else 1.2 * body


def _inline_fractions(ln: Line, bars: list[tuple[float, float, float]]) -> None:
    """A short rule between stacked small glyphs belongs to the same inline atom."""
    for left, right, y in bars:
        if not ln.base - 0.5 * ln.size < y < ln.base or right < ln.x0 or left > ln.x1:
            continue
        group = [c for c in ln.chars if left <= (c.x0 + c.x1) / 2 <= right and not c.c.isspace()]
        if len(group) < 2 or any(c.size >= 0.85 * ln.size for c in group):
            continue
        top, bottom = [], []
        for c in group:
            baseline = c.original_base if c.original_base is not None else c.base
            (top if baseline < y else bottom).append(c)
        if not top or not bottom:
            continue
        # Only reconstruct unambiguous single-glyph operands. More elaborate
        # stacks retain the full source rectangle for the reader's image fallback.
        simple = len(top) == len(bottom) == 1 and all(c.c.isalnum() for c in group)
        tex = (r"\frac{" + _glyph(top[0])[1] + "}{" + _glyph(bottom[0])[1] + "}") if simple else ""
        atom = Ch(
            "∕",
            "",
            ln.size,
            False,
            min(left, *(c.x0 for c in group)),
            min(y, *(c.y0 for c in group)),
            max(right, *(c.x1 for c in group)),
            max(y, *(c.y1 for c in group)),
            ln.base,
            kind="M",
            fraction=tex,
        )
        start = ln.chars.index(group[0])
        end = ln.chars.index(group[-1])
        ln.chars[start : end + 1] = [atom]


def _resolve_neutrals(chars: list[Ch]) -> None:
    """Neutral chars between two math (or two code) chars join that run; others become text."""
    i = 0
    while i < len(chars):
        if chars[i].kind != "N":
            i += 1
            continue
        j = i
        while j < len(chars) and chars[j].kind == "N":
            j += 1
        before = chars[i - 1].kind if i else None
        after = chars[j].kind if j < len(chars) else None
        kind = before if before == after and before in ("M", "C") else "T"
        # At the end of a math run a numeric operand may use the prose font.
        # Stop before sentence punctuation and ordinary numbers in the prose.
        if before == "M" and kind == "T":
            tail = "".join(c.c for c in chars[i:j])
            operator = r"\s*[+−=<>/×-]\s*"
            if chars[i - 1].c in "+−=<>/×-":
                operator = r"\s*"
            operand = re.match(operator + r"\d+(?:\.\d+)?", tail)
            if operand:
                for c in chars[i : i + operand.end()]:
                    c.kind = "M"
                i += operand.end()
        for c in chars[i:j]:
            c.kind = kind
        i = j


def _unbalanced_math(latex: str) -> bool:
    stack = []
    for ch in re.sub(r"\\[{}]", "", latex):
        if ch in "([":
            stack.append(ch)
        elif ch in ")]":
            if not stack or stack.pop() != {")": "(", "]": "["}[ch]:
                return True
    return bool(stack)


def _segments(ln: Line, page: pymupdf.Page, bounds: pymupdf.Rect) -> list[Segment]:
    segs: list[Segment] = []
    run: list[Ch] = []
    for c in [*ln.chars, None]:
        if c is not None and run and c.kind == run[0].kind:
            run.append(c)
            continue
        if run:
            kind = run[0].kind
            if kind == "M":
                glyphs = "".join(ch.c for ch in run)
                lead = len(run) - len(glyphs.lstrip())
                trail = len(run) - len(glyphs.rstrip())
                core = run[lead : len(run) - trail]
                if lead:
                    segs.append(("t", " "))
                latex = _latex(core, ln.size, ln.base)
                # These reconstructions can be valid TeX even when glyphs or 2D layout were lost.
                uncertain = (
                    _unbalanced_math(latex)
                    or not latex
                    or any(ch.fraction == "" for ch in core)
                    or latex.count(r"\frac{") > sum(bool(ch.fraction) for ch in core)
                    or any(token in latex for token in (r"\surd", "{}^", "{}_"))
                    or any(
                        not ch.c.isspace()
                        and (
                            ch.c < " "
                            or ch.c == "\ufffd"
                            or unicodedata.category(ch.c) in ("Co", "Cn")
                        )
                        for ch in core
                    )
                )
                box = pymupdf.Rect(
                    min(ch.x0 for ch in core), min(ch.y0 for ch in core),
                    max(ch.x1 for ch in core), max(ch.y1 for ch in core),
                ) * page.rotation_matrix & bounds  # fmt: skip
                bbox = tuple(
                    round(min(max(v / size, 0), 1), 4)
                    for v, size in zip(box, (bounds.width, bounds.height) * 2, strict=True)
                )
                segs.append(("m", latex, MathSource(page.number, bbox, uncertain)))
                if trail:
                    segs.append(("t", " "))
            elif kind == "C":
                segs.append(("c", "".join(ch.c for ch in run).strip()))
            else:
                segs.append(("t", "".join(ch.c for ch in run)))
        run = [c] if c is not None else []
    return _merge(segs)


# -- math -> LaTeX -------------------------------------------------------------------------
def _latex(chars: list[Ch], ref_size: float, ref_base: float) -> str:
    # control chars / U+FFFD are unmapped glyphs that KaTeX would reject
    keep = [c for c in chars if not c.c.isspace() and ord(c.c[0]) >= 32 and c.c != "\ufffd"]
    chars = _attach_accents(keep)
    if not chars:
        return ""
    out: list[tuple[str, str]] = []  # (style, latex) pieces, letters merged by style later
    i = 0
    prev: Ch | None = None
    while i < len(chars):
        c = chars[i]
        lvl = _level(c, ref_size, ref_base)
        if lvl == 0:
            out.append(_glyph(c))
            prev = c
            i += 1
            continue
        j = i
        while j < len(chars) and _level(chars[j], ref_size, ref_base) != 0:
            j += 1
        group = chars[i:j]
        sup = [g for g in group if _level(g, ref_size, ref_base) > 0]
        sub = [g for g in group if _level(g, ref_size, ref_base) < 0]
        has_base = (
            prev is not None
            and group[0].x0 - prev.x1 < 0.35 * ref_size
            and prev.c not in "−-+=(<>[{,←→×·"  # an operator carries no script: a fraction follows
        )
        if not has_base and sup and sub:
            out.append(("", rf"\frac{{{_sub_latex(sup)}}}{{{_sub_latex(sub)}}}"))
        else:
            if not has_base:
                out.append(("", "{}"))
            if sub:
                out.append(("", f"_{{{_sub_latex(sub)}}}"))
            if sup:
                out.append(("", f"^{{{_sub_latex(sup)}}}"))
        prev = None
        i = j
    return _render(out)


def _sub_latex(chars: list[Ch]) -> str:
    size = max(c.size for c in chars)
    base = statistics.median(c.base for c in chars if c.size >= 0.8 * size)
    return _latex(chars, size, base)


def _level(c: Ch, ref_size: float, ref_base: float) -> int:
    off = ref_base - c.base
    if c.size >= 0.8 * ref_size or abs(off) <= 0.12 * ref_size:
        return 0
    return 1 if off > 0 else -1


def _attach_accents(chars: list[Ch]) -> list[Ch]:
    out = []
    for i, c in enumerate(chars):
        if c.c not in ACCENTS or len(chars) == 1:
            out.append(c)
            continue
        mid = (c.x0 + c.x1) / 2
        near = [o for o in (chars[i - 1] if i else None, chars[i + 1] if i + 1 < len(chars) else None)
                if o is not None and o.c not in ACCENTS]  # fmt: skip
        if not near:
            out.append(c)
            continue
        min(near, key=lambda o: abs((o.x0 + o.x1) / 2 - mid)).accent = ACCENTS[c.c]
    return out


def _glyph(c: Ch) -> tuple[str, str]:
    if c.fraction is not None:
        return "", c.fraction
    font, ch = c.font, c.c
    if ch in GREEK:
        tex = "\\" + GREEK[ch]
    elif ch in SYMBOLS:
        tex = SYMBOLS[ch]
    elif ch.isascii():
        tex = ch
    elif unicodedata.category(ch) in ("Co", "Cn") or ch == "�":
        tex = ""  # glyph without Unicode (big delimiters of CMEX): drop
    else:
        tex = ch
    style = ""
    if ch.isalpha() and ch.isascii():
        if re.search(r"CMSY|CMBSY", font) and ch.isupper():
            style = "cal"
        elif re.search(r"MSBM", font) and ch.isupper():
            style = "bb"
        elif re.search(r"EUF", font):
            style = "frak"
        elif re.search(r"SansSerif", font):
            style = "sf"
        elif re.match(r"CMBX", font):
            style = "bf"
        elif c.bold or re.search(r"CMMIB", font):
            style = "bold"
        elif TEX_ROMAN.match(font) or re.search(r"ComputerModern(Roman|BoldExt)", font):
            style = "rm"
    elif c.bold and tex.startswith("\\") and ch in GREEK:
        style = "bold"
    if c.accent:
        return ("", f"{c.accent}{{{_wrap(style, tex)}}}")
    return (style, tex)


def _wrap(style: str, tex: str) -> str:
    if style == "rm":
        if tex in OPERATORS:
            return f"\\{tex}"
        return rf"\operatorname{{{tex}}}" if len(tex) > 2 else rf"\mathrm{{{tex}}}"
    cmd = {"cal": r"\mathcal", "bb": r"\mathbb", "frak": r"\mathfrak",
           "sf": r"\boldsymbol{\mathsf", "bold": r"\boldsymbol", "bf": r"\mathbf"}.get(style)  # fmt: skip
    if cmd is None:
        return tex
    return f"{cmd}{{{tex}}}}}" if style == "sf" else f"{cmd}{{{tex}}}"


def _render(pieces: list[tuple[str, str]]) -> str:
    merged: list[tuple[str, str]] = []
    for style, tex in pieces:
        if style and merged and merged[-1][0] == style:
            merged[-1] = (style, merged[-1][1] + tex)
        else:
            merged.append((style, tex))
    out = ""
    for style, tex in merged:
        piece = _wrap(style, tex) if style else tex
        if re.search(r"\\[A-Za-z]+$", out) and piece[:1].isalpha():
            out += " "
        out += piece
    return out


# -- paragraphs ----------------------------------------------------------------------------
def _merge(segs: list[Segment]) -> list[Segment]:
    out: list[Segment] = []
    for seg in segs:
        kind, val = seg[:2]
        if not val and kind != "m":
            continue
        if out and out[-1][0] == kind == "t":
            out[-1] = ("t", out[-1][1] + val)
        else:
            out.append(seg)
    return out


def _join(a, b, hyphenated: set[str], kind: BlockKind) -> list[Segment]:
    if kind is not BlockKind.TEXT and kind is not BlockKind.HEADING:
        return [*a, ("t", "\n"), *b]
    if a and b and a[-1][0] == "t" == b[0][0] and a[-1][1].rstrip().endswith("-"):
        left = a[-1][1].rstrip()
        right = b[0][1].lstrip()
        w1 = re.search(r"[^\W\d_][\w-]*$", left)
        w2 = re.match(r"[^\W\d_][\w-]*", right)
        if right[:1].islower() and w1 and w2:
            keep = f"{w1.group(0)}{w2.group(0)}".lower() in hyphenated  # "symbol-" + "to-number"
            return _merge([*a[:-1], ("t", left if keep else left[:-1]), ("t", right), *b[1:]])
    if a and b and a[-1][0] == "t" == b[0][0] and CJK.match(a[-1][1].rstrip()[-1:] or " ") \
            and CJK.match(b[0][1].lstrip()[:1] or " "):  # fmt: skip
        return _merge([*a[:-1], ("t", a[-1][1].rstrip()), ("t", b[0][1].lstrip()), *b[1:]])
    if (
        a
        and b
        and a[-1][0] == b[0][0] == "c"
        and re.search(r"[\w-]+\.$", a[-1][1])
        and re.match(r"[\w-]+\.[A-Za-z]{2,}\b", b[0][1])
    ):
        # Publishers wrap long domains between labels: wordnet. / princeton.edu.
        return [*a[:-1], ("c", a[-1][1] + b[0][1]), *b[1:]]
    return _merge([*a, ("t", " "), *b])


def _strip_bullet(segs):
    if segs and segs[0][0] == "t" and segs[0][1].lstrip().startswith(BULLET):
        return [("t", "• " + segs[0][1].lstrip()[1:].lstrip()), *segs[1:]]
    return segs


def _split_long(p: Para) -> list[Para]:
    """Cut a long paragraph at sentence ends; the bbox is shared out by text length."""
    total = sum(len(seg[1]) for seg in p.segs)
    cjk = sum(len(CJK.findall(seg[1])) for seg in p.segs)
    limit = MAX_CHARS // 3 if cjk > 0.3 * total else MAX_CHARS
    if p.kind is not BlockKind.TEXT or total <= 1.2 * limit:
        return [p]
    chunks: list[list[Segment]] = []
    cur: list[Segment] = []
    n = 0
    for seg in p.segs:
        kind, val = seg[:2]
        pos = 0
        if kind == "t":
            for m in SENTENCE_END.finditer(val):
                if n + m.start() - pos >= limit:
                    cur.append(("t", val[pos : m.start()]))
                    chunks.append(cur)
                    cur, n, pos = [], 0, m.end()
        cur.append(("t", val[pos:]) if pos else seg)
        n += len(val) - pos
    if chunks and n < 0.3 * limit:
        if _has_text(cur):
            chunks[-1] += [("t", " "), *cur]  # no stub of half a sentence at the end
    elif _has_text(cur):
        chunks.append(cur)
    x0, y0, x1, y1 = p.rect
    out, done = [], 0
    for segs in chunks:
        size = sum(len(seg[1]) for seg in segs)
        top, done = y0 + (y1 - y0) * done / total, done + size
        out.append(Para(p.kind, p.page, [x0, top, x1, y0 + (y1 - y0) * done / total], _merge(segs)))
    return out


def _has_text(segs) -> bool:
    return any(seg[0] != "t" or seg[1].strip() for seg in segs)


def _first_char(segs) -> str:
    if not segs or segs[0][0] != "t":
        return ""
    return next((seg[1].lstrip()[:1] for seg in segs if seg[1].strip()), "")


def _last_char(segs) -> str:
    return segs[-1][1].rstrip()[-1:] if segs and segs[-1][0] == "t" else ""


def _union(r, s) -> list[float]:
    return [min(r[0], s[0]), min(r[1], s[1]), max(r[2], s[2]), max(r[3], s[3])]


def _code_text(p: Para) -> str:
    return "".join(seg[1] for seg in p.segs) if p.kind is BlockKind.CODE else ""


def _tag(segs) -> tuple[str, dict]:
    w = TagWriter()
    for seg in segs:
        kind, val = seg[:2]
        if len(seg) == 3:
            w.protect(SpanKind.MATH, val, seg[2])
        elif kind == "c":
            w.protect(SpanKind.CODE, val)
        else:
            pos = 0
            for m in REF_RE.finditer(val):
                w.text(val[pos : m.start()])
                w.protect(SpanKind.REF, m.group(0))
                pos = m.end()
            w.text(val[pos:])
    text, spans = w.result()
    return re.sub(r"[ \t]+", " ", text).strip(), spans
