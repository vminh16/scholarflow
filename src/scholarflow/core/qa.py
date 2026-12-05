"""Automatic checks on a translated block; issues drive a retry with feedback."""

import unicodedata

from scholarflow.core import langs
from scholarflow.core.glossary import Term
from scholarflow.core.models import Block
from scholarflow.core.tags import strip_tags, tag_problems

# between alphabetic languages (vi runs ~1.1-1.5x en); scaled by script density for CJK
MIN_LEN_RATIO, MAX_LEN_RATIO = 0.5, 3.0


def check(
    block: Block, translated: str, terms: list[Term], source: str = "en", target: str = "vi"
) -> list[str]:
    issues = tag_problems(block.text, translated)
    low = unicodedata.normalize("NFC", translated).lower()
    issues += [
        f'glossary: "{t.source}" must be "{t.rendering()}"'
        for t in terms
        if unicodedata.normalize("NFC", t.expected()).lower() not in low
    ]
    src_plain = strip_tags(block.text).strip()
    out_plain = strip_tags(translated).strip()
    if leaked := langs.foreign_scripts(src_plain, out_plain, target):
        issues.append(
            f"unexpected {'/'.join(sorted(leaked))} characters in {langs.name(target)} translation"
        )
    src_len = len(src_plain)
    out_len = len(out_plain)
    src_d = langs.text_density(src_plain, source)
    scale = langs.text_density(out_plain, target) / src_d
    if src_len >= 40 * src_d and not (
        MIN_LEN_RATIO * scale <= out_len / src_len <= MAX_LEN_RATIO * scale
    ):
        issues.append(f"length ratio {out_len / src_len:.2f} looks like an omission or addition")
    return issues


def is_hard_issue(issue: str) -> bool:
    return not issue.startswith("glossary:")
