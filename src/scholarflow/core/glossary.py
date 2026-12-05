"""Glossary: seed terms + user overrides, matched with Aho-Corasick on whole words."""

import hashlib
import json
import unicodedata
from dataclasses import asdict, dataclass
from enum import StrEnum

import ahocorasick


class Policy(StrEnum):
    TRANSLATE = "TRANSLATE"  # "regularization term" -> "số hạng chính quy hóa"
    PARENTHETICAL = "PARENTHETICAL"  # "chính sách (policy)"
    KEEP_EN = "KEEP_EN"  # "minibatch" stays English


@dataclass(frozen=True, slots=True)
class Term:
    source: str
    target: str
    policy: Policy = Policy.TRANSLATE

    def rendering(self) -> str:
        """What the translation must contain for this term."""
        if self.policy is Policy.KEEP_EN or not self.target:
            return self.source
        if self.policy is Policy.PARENTHETICAL:
            return f"{self.target} ({self.source})"
        return self.target

    def expected(self) -> str:
        """Minimal evidence QA looks for (parenthetical form is only required once per section)."""
        return self.source if self.policy is Policy.KEEP_EN or not self.target else self.target


def parse_terms(raw: list[dict]) -> list[Term]:
    """Validate glossary entries coming from files or the UI."""
    terms = []
    for i, e in enumerate(raw):
        source = unicodedata.normalize("NFC", str(e.get("source", "")).strip())
        target = unicodedata.normalize("NFC", str(e.get("target", "")).strip())
        if not source:
            raise ValueError(f"entry {i}: empty source")
        terms.append(Term(source, target, Policy(e.get("policy", Policy.TRANSLATE))))
    return terms


class Glossary:
    def __init__(self, seed: list[Term], user: list[Term] | None = None):
        self.seed = seed
        self.user = user or []
        seed_map = {unicodedata.normalize("NFC", t.source).lower(): t for t in seed}
        user_map = {unicodedata.normalize("NFC", t.source).lower(): t for t in self.user}
        merged = {**seed_map, **user_map}  # user wins
        self.terms = list(merged.values())
        self._auto = ahocorasick.Automaton()
        seed_only = [t for k, t in seed_map.items() if k not in user_map]
        for group in (seed_only, list(user_map.values())):
            for t in group:
                w = unicodedata.normalize("NFC", t.source).lower()
                if len(w) >= 5 and w.endswith("y") and w[-2] not in "aeiou":
                    ies = w[:-1] + "ies"
                    self._auto.add_word(ies, (len(ies), True, t))
            for t in group:
                w = unicodedata.normalize("NFC", t.source).lower()
                self._auto.add_word(w, (len(w), False, t))
        if self.terms:
            self._auto.make_automaton()

    def match(self, text: str) -> list[Term]:
        """Whole-word matches, longest first when nested, in order of appearance, deduplicated."""
        if not self.terms:
            return []
        low = unicodedata.normalize("NFC", text).lower()
        hits = []
        for end, (mlen, is_ies, term) in self._auto.iter(low):
            start = end - mlen + 1
            before = low[start - 1] if start > 0 else " "
            after = low[end + 1] if end + 1 < len(low) else " "
            if not is_ies and mlen >= 5:  # plural: "networks", "biases"; not "mean" in "means of"
                for suffix in ("s", "es"):
                    if low.startswith(suffix, end + 1):
                        nxt = end + 1 + len(suffix)
                        after = low[nxt] if nxt < len(low) else " "
                        break
            if not (before.isalnum() or after.isalnum()):
                hits.append((start, end, term))
        hits.sort(key=lambda h: (h[0], h[0] - h[1]))
        out, seen, covered_to = [], set(), -1
        for start, end, term in hits:
            if start <= covered_to:
                continue  # shorter term nested inside a longer match
            covered_to = end
            if term.source not in seen:
                seen.add(term.source)
                out.append(term)
        return out

    def fingerprint(self, terms: list[Term]) -> str:
        """Stable id of the terms that influence one block (part of the cache key)."""
        payload = json.dumps([asdict(t) for t in terms], ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(payload.encode()).hexdigest()[:16]
