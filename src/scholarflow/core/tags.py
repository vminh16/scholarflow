"""Placeholder tags (<m1/>, <c2/>, <r3/>) that protect math, code and references during translation."""

import re
from collections import Counter

from scholarflow.core.models import MathSource, Span, SpanKind

TAG_RE = re.compile(r"<([mcr])(\d+)/>")


class TagWriter:
    """Builds masked text: append plain text, or protect a span and append its tag."""

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.spans: dict[str, Span] = {}
        self._counts: Counter[SpanKind] = Counter()

    def text(self, s: str) -> None:
        self.parts.append(s)

    def protect(self, kind: SpanKind, value: str, source: MathSource | None = None) -> None:
        self._counts[kind] += 1
        tag = f"<{kind.value}{self._counts[kind]}/>"
        self.spans[tag] = Span(kind, value, source)
        self.parts.append(tag)

    def result(self) -> tuple[str, dict[str, Span]]:
        return "".join(self.parts), self.spans


def tag_counts(text: str) -> Counter[str]:
    return Counter(m.group(0) for m in TAG_RE.finditer(text))


def tag_problems(source: str, translated: str) -> list[str]:
    """Tags lost or invented by the translator, e.g. ['missing <m1/>', 'extra <m3/>']."""
    src, out = tag_counts(source), tag_counts(translated)
    return [f"missing {t}" for t in sorted(src - out)] + [f"extra {t}" for t in sorted(out - src)]


def strip_tags(text: str) -> str:
    return TAG_RE.sub("", text)
