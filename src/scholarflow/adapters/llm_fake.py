"""Offline translator for demos and tests: echoes the source, applies the glossary, keeps tags."""

import asyncio
import re
from collections.abc import AsyncIterator

_GLOSSARY_LINE = re.compile(r"^- (.+?) => (.+)$", re.M)


class FakeTranslator:
    name = "fake"

    def __init__(self, delay: float = 0.01):
        self.delay = delay

    async def stream(self, system: str, user: str, *, max_tokens: int = 1024) -> AsyncIterator[str]:
        text = user.rsplit("Translate:\n", 1)[-1]
        for source, rendering in _GLOSSARY_LINE.findall(user.split("\n\n", 1)[0]):
            if len(source) >= 5 and source.endswith("y") and source[-2].lower() not in "aeiou":
                pat = rf"\b(?:{re.escape(source[:-1])}ies|{re.escape(source)}(?:es|s)?)\b"
            elif len(source) >= 5:
                pat = rf"\b{re.escape(source)}(?:es|s)?\b"
            else:
                pat = rf"\b{re.escape(source)}\b"
            text = re.sub(pat, rendering.replace("\\", r"\\"), text, flags=re.I)
        for word in re.split(r"(\s+)", "[VI] " + text):
            await asyncio.sleep(self.delay)
            yield word
