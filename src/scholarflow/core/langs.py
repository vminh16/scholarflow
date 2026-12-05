"""Languages a book can be translated from/to: names for the prompt, scripts and density for QA."""

import re

# code -> (English name for the prompt, characters per English character: CJK packs more per char)
LANGS: dict[str, tuple[str, float]] = {
    "en": ("English", 1.0),
    "vi": ("Vietnamese", 1.0),
    "fr": ("French", 1.0),
    "de": ("German", 1.0),
    "es": ("Spanish", 1.0),
    "pt": ("Portuguese", 1.0),
    "it": ("Italian", 1.0),
    "ru": ("Russian", 1.0),
    "id": ("Indonesian", 1.0),
    "th": ("Thai", 1.0),
    "zh": ("Simplified Chinese", 0.3),
    "ja": ("Japanese", 0.4),
    "ko": ("Korean", 0.45),
}

# scripts an LLM leaks into other languages; Latin and Greek are left out (Greek is math)
SCRIPTS = {
    "Han": re.compile(r"[㐀-䶿一-鿿豈-﫿]"),
    "Kana": re.compile(r"[぀-ヿ]"),
    "Hangul": re.compile(r"[가-힯ᄀ-ᇿ]"),
    "Cyrillic": re.compile(r"[Ѐ-ӿ]"),
    "Thai": re.compile(r"[฀-๿]"),
}
NATIVE = {
    "zh": {"Han"},
    "ja": {"Han", "Kana"},
    "ko": {"Hangul", "Han"},
    "ru": {"Cyrillic"},
    "th": {"Thai"},
}


def name(code: str) -> str:
    return LANGS[code][0]


def density(code: str) -> float:
    return LANGS[code][1]


def text_density(text: str, code: str) -> float:
    """The language's density only if the text is really written in it (code and formulas are not)."""
    dense = sum(len(SCRIPTS[k].findall(text)) for k in ("Han", "Kana", "Hangul"))
    return density(code) if dense > 0.3 * max(1, len(text)) else 1.0


def scripts(text: str) -> set[str]:
    return {s for s, rx in SCRIPTS.items() if rx.search(text)}


def foreign_scripts(source: str, translated: str, target: str) -> set[str]:
    """Scripts in the output that neither the target language nor the source paragraph uses."""
    return scripts(translated) - NATIVE.get(target, set()) - scripts(source)


def validate(source: str, target: str) -> None:
    for code in (source, target):
        if code not in LANGS:
            raise ValueError(f"unsupported language {code!r}; known: {', '.join(LANGS)}")
    if source == target:
        raise ValueError("source and target language are the same")
