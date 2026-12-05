"""Translate one block: glossary -> prompt -> stream -> QA -> retry with feedback -> cache."""

import hashlib
import json
import math
import re
from collections.abc import Awaitable, Callable

from scholarflow.core import langs
from scholarflow.core.glossary import Glossary, Term
from scholarflow.core.models import Block, BlockKind, Status, Translation
from scholarflow.core.ports import TranslationCache, TranslationTruncated, Translator
from scholarflow.core.qa import check, is_hard_issue
from scholarflow.core.tags import strip_tags

PROMPT_VERSION = "2"  # bump when the prompts change, so old cache entries are not reused


def system_prompt(source: str = "en", target: str = "vi") -> str:
    """For en->vi this is the exact v2 prompt, so existing caches stay valid."""
    src, tgt = langs.name(source), langs.name(target)
    style = (
        '- Use standard Vietnamese academic terminology; "term" in a math expression means "số hạng".'
        if target == "vi"
        else f"- Use standard {tgt} academic terminology."
    )
    return f"""You translate {src} technical books (math, machine learning, computer science) into {tgt}.
Rules:
- Translate the whole paragraph faithfully. Never summarize, skip, or add explanations.
- Placeholder tags like <m1/>, <c2/>, <r3/> stand for formulas, code and references. Copy every tag exactly once, unchanged, where it belongs in the {tgt} sentence.
- Use the glossary renderings exactly as given.
{style}
- Output only the {tgt} translation."""


SYSTEM_PROMPT = system_prompt()

OnDelta = Callable[[str, str], Awaitable[None] | None]  # (block_id, chunk)
OnReset = Callable[[str], Awaitable[None] | None]

_SENTENCE_BOUNDARY = re.compile(r"(?<=[.?!])\s+(?=[A-Z0-9])")


def extract_context_sentence(text: str, max_chars: int = 200) -> str:
    cleaned = strip_tags(text).strip()
    if not cleaned or max_chars <= 0:
        return ""
    sentences = [s for s in _SENTENCE_BOUNDARY.split(cleaned) if s.strip()]
    if not sentences:
        return ""
    last = sentences[-1].strip()
    if len(last) <= max_chars:
        return last
    tail = last[-max_chars:]
    if not last[-max_chars - 1].isspace() and not tail[0].isspace():
        space_idx = tail.find(" ")
        if space_idx != -1:
            tail = tail[space_idx + 1 :]
    return tail.strip()


def build_user_prompt(
    block: Block, previous: Block | None, terms: list[Term], feedback: list[str]
) -> str:
    parts = []
    if terms:
        parts.append("Glossary:\n" + "\n".join(f"- {t.source} => {t.rendering()}" for t in terms))
    if previous is not None and block.kind != BlockKind.HEADING:
        ctx = extract_context_sentence(previous.text)
        if ctx:
            parts.append(f"Previous sentence (context only, do not translate):\n{ctx}")
    if feedback:
        parts.append(
            "Your previous attempt had these problems, fix them:\n- " + "\n- ".join(feedback)
        )
    parts.append(f"Translate:\n{block.text}")
    return "\n\n".join(parts)


class TranslationService:
    def __init__(
        self,
        translator: Translator,
        cache: TranslationCache,
        glossary: Glossary,
        max_retries: int = 2,
        source: str = "en",
        target: str = "vi",
    ):
        langs.validate(source, target)
        self.source, self.target = source, target
        self.system = system_prompt(source, target)
        self.translator = translator
        self.cache = cache
        self.glossary = glossary
        self.max_retries = max_retries

    def cache_key(self, block: Block, previous: Block | None) -> str:
        terms = self.glossary.match(block.text)
        ctx = (
            extract_context_sentence(previous.text)
            if previous and block.kind != BlockKind.HEADING
            else ""
        )
        payload = [
            PROMPT_VERSION,
            self.translator.name,
            block.text,
            ctx,
            self.glossary.fingerprint(terms),
        ]
        if (self.source, self.target) != ("en", "vi"):  # en->vi keys predate languages: keep them
            payload.append(f"{self.source}>{self.target}")
        return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()

    def cached(self, block: Block, previous: Block | None) -> Translation | None:
        if (hit := self.cache.get(self.cache_key(block, previous))) is None:
            return None
        terms = self.glossary.match(block.text)
        issues = check(block, hit, terms, self.source, self.target)
        if any(is_hard_issue(i) for i in issues):
            return None
        if issues:
            return Translation(block.id, hit, Status.FLAGGED, issues)
        return Translation(block.id, hit, Status.DONE)

    async def translate(
        self,
        block: Block,
        previous: Block | None,
        on_delta: OnDelta,
        on_reset: OnReset,
    ) -> Translation:
        key = self.cache_key(block, previous)  # the glossary may change while we stream
        if (cached_item := self.cached(block, previous)) is not None:
            return cached_item
        terms = self.glossary.match(block.text)
        feedback: list[str] = []
        out = ""
        attempt = 0
        # Estimate source tokens at four characters each; context and retry feedback add no output.
        max_tokens = max(128, min(1024, 3 * math.ceil(len(block.text) / 4) + 64))
        while True:
            if attempt:
                await _call(on_reset, block.id)
            out = ""
            prompt = build_user_prompt(block, previous, terms, feedback)
            truncation = []
            try:
                async for chunk in self.translator.stream(
                    self.system, prompt, max_tokens=max_tokens
                ):
                    out += chunk
                    await _call(on_delta, block.id, chunk)
            except TranslationTruncated as exc:
                truncation.append(str(exc))
            out = out.strip()
            feedback = check(block, out, terms, self.source, self.target) + truncation
            if not feedback:
                self.cache.put(key, out)
                return Translation(block.id, out, Status.DONE)

            max_retries = max(0, self.max_retries)
            allowed_retries = (
                min(1, max_retries) if not any(is_hard_issue(i) for i in feedback) else max_retries
            )
            if attempt < allowed_retries:
                attempt += 1
                continue
            break

        if not any(is_hard_issue(i) for i in feedback):
            self.cache.put(key, out)
        return Translation(block.id, out, Status.FLAGGED, feedback)


async def _call(fn, *args) -> None:
    result = fn(*args)
    if result is not None:
        await result
