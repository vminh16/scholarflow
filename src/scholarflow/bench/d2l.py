"""Extract translatable units from D2L Markdown sources into benchmark items."""

import re
from dataclasses import dataclass
from pathlib import Path

from scholarflow.core.glossary import Glossary
from scholarflow.core.models import SpanKind
from scholarflow.core.tags import TagWriter

LICENSE = "CC BY-SA 4.0"
SKIP_DIRS = {"chapter_references", "chapter_notation"}  # bibliography / symbol tables

# order matters: refs contain backticks, so they must win over inline code
_INLINE = re.compile(
    r"(?P<ref>:(?:numref|eqref|cite|citet|ref):`[^`]+`)"
    r"|(?P<math>(?<![\\$])\$(?!\$)(?:\\.|[^$\\\n])+?\$)"  # `\$` is a dollar sign, not math
    r"|(?P<code>`[^`\n]+`)"
)
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*$")
_FIGURE = re.compile(r"^!\[(?P<cap>.*)\]\((?P<path>[^)]+)\)")
_LIST = re.compile(r"^\s*(?:[*+-]|\d+\.)\s+")
_DIRECTIVE = re.compile(r"^:(label|eqlabel|width|bibliography|begin_tab|end_tab):")

POLYSEMY = re.compile(
    r"\b(terms?|kernels?|fields?|features?|bias(?:es)?|norms?|modes?|moments?|support|"
    r"likelihood|differentiation|feedforward|projection|yield|sample|ground truth)\b",
    re.I,
)


@dataclass
class Unit:
    kind: str  # text | heading | list_item | figure_caption | display_math
    raw: str
    section: str
    image: str | None = None


_LINK = re.compile(r"\[([^\]]+)\]\((?:https?://|#)[^)]*\)")
_HIGHLIGHT = re.compile(r"[\[(]\*\*(.+?)\*\*[\])]")


def mask(raw: str) -> tuple[str, dict]:
    raw = _LINK.sub(r"\1", raw)  # keep link text, drop URL: it is not translated
    raw = _HIGHLIGHT.sub(r"**\1**", raw)  # d2lbook highlight markup [**…**] / (**…**)
    w = TagWriter()
    pos = 0
    for m in _INLINE.finditer(raw):
        w.text(raw[pos : m.start()].replace("\\$", "$"))
        if m.group("ref"):
            w.protect(SpanKind.REF, m.group("ref"))
        elif m.group("math"):
            w.protect(SpanKind.MATH, m.group("math")[1:-1].strip())
        else:
            w.protect(SpanKind.CODE, m.group("code")[1:-1])
        pos = m.end()
    w.text(raw[pos:].replace("\\$", "$"))
    text, spans = w.result()
    return text, {t: {"kind": s.kind.value, "value": s.value} for t, s in spans.items()}


def parse_units(md: str) -> list[Unit]:
    """Split a D2L Markdown file into units, skipping code, framework tabs and tables."""
    units: list[Unit] = []
    section = ""
    buf: list[str] = []
    buf_kind = "text"
    in_code = in_tab = False
    display: list[str] | None = None

    def flush() -> None:
        nonlocal buf, buf_kind
        raw = " ".join(s.strip() for s in buf).strip()
        if raw:
            units.append(Unit(buf_kind, raw, section))
        buf, buf_kind = [], "text"

    for line in md.splitlines():
        s = line.strip()
        if s.startswith("```"):
            flush()
            in_code = not in_code
            continue
        if in_code:
            continue
        if s.startswith(":begin_tab:"):
            flush()
            in_tab = True
            continue
        if s.startswith(":end_tab:"):
            in_tab = False
            continue
        if in_tab:
            continue
        if display is not None:  # inside a multi-line $$ … $$
            display.append(line)
            if s.endswith("$$"):
                units.append(Unit("display_math", "\n".join(display).strip("$ \n"), section))
                display = None
            continue
        if s.startswith("$$"):
            flush()
            if len(s) > 2 and s.endswith("$$"):
                units.append(Unit("display_math", s.strip("$ "), section))
            else:
                display = [line]
            continue
        if not s or s.startswith("|") or _DIRECTIVE.match(s) or s.startswith("%%"):
            flush()
            continue
        if h := _HEADING.match(s):
            flush()
            section = h.group(2)
            units.append(Unit("heading", section, section))
            continue
        if f := _FIGURE.match(s):
            flush()
            units.append(Unit("figure_caption", f.group("cap"), section, image=f.group("path")))
            continue
        if _LIST.match(line):
            flush()
            buf_kind = "list_item"
            buf.append(_LIST.sub("", line, count=1))
            continue
        buf.append(line)
    flush()
    return units


def extract(root: Path, commit: str, glossary: Glossary) -> list[dict]:
    items: list[dict] = []
    for path in sorted(root.glob("chapter_*/*.md")):
        if path.parent.name in SKIP_DIRS:
            continue
        rel = path.relative_to(root).as_posix()
        units = parse_units(path.read_text(encoding="utf-8"))
        for i, u in enumerate(units):
            if u.kind == "display_math":
                continue
            en, spans = mask(u.raw)
            prev = next((x for x in reversed(units[:i]) if x.kind != "display_math"), None)
            nxt = next((x for x in units[i + 1 :] if x.kind != "display_math"), None)
            near = [
                x.raw
                for x in (units[i - 1] if i else None, units[i + 1] if i + 1 < len(units) else None)
                if x is not None and x.kind == "display_math"
            ]
            items.append(
                {
                    "id": f"d2l/{rel}#{i}",
                    "source": {
                        "corpus": "d2l-en",
                        "commit": commit[:7],
                        "path": rel,
                        "license": LICENSE,
                    },
                    "kind": u.kind,
                    "section": u.section,
                    "en": en,
                    "spans": spans,
                    "context": {
                        "prev": prev.raw if prev else "",
                        "next": nxt.raw if nxt else "",
                        "display_math": near,
                        "image": _image_url(commit, path, u.image),
                    },
                    "terms": [
                        {"source": t.source, "target": t.target, "policy": t.policy.value}
                        for t in glossary.match(en)
                    ],
                    "features": features(u.kind, en, spans, bool(near)),
                    "vi_draft": None,
                    "vi": None,
                    "review": {"status": "todo", "by": None, "notes": ""},
                }
            )
    return items


def features(kind: str, en: str, spans: dict, near_display: bool) -> list[str]:
    if kind == "heading":
        return ["heading"]
    if kind == "figure_caption":
        return ["figure_caption"]
    n_math = sum(1 for s in spans.values() if s["kind"] == "m")
    f = []
    if n_math >= 3:
        f.append("math_heavy")
    elif n_math:
        f.append("math")
    if near_display:
        f.append("near_display")
    if any(s["kind"] in ("r", "c") for s in spans.values()):
        f.append("ref_code")
    if POLYSEMY.search(en):
        f.append("polysemy")
    return f or ["prose"]


def _image_url(commit: str, md_path: Path, rel: str | None) -> str | None:
    if not rel:
        return None
    root = md_path.parent.parent
    target = (md_path.parent / rel).resolve().relative_to(root.resolve()).as_posix()
    return f"https://raw.githubusercontent.com/d2l-ai/d2l-en/{commit}/{target}"
