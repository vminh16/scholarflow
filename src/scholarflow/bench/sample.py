"""Stratified sampling of benchmark items by feature, spread across source files."""

import random
from collections import Counter

QUOTAS = {  # filled in this order; an item counts once, for the first quota it fills
    "figure_caption": 25,
    "near_display": 30,
    "math_heavy": 60,
    "ref_code": 30,
    "polysemy": 40,
    "math": 40,
    "prose": 15,
    "heading": 10,
}
MIN_CHARS, MAX_CHARS = 60, 1200  # skip fragments and walls of text (not for headings/captions)
PER_FILE = 3


def eligible(item: dict) -> bool:
    if item["kind"] in ("heading", "figure_caption"):
        return 3 <= len(item["en"]) <= 200
    return MIN_CHARS <= len(item["en"]) <= MAX_CHARS


def sample(pool: list[dict], seed: int = 13, quotas: dict[str, int] = QUOTAS) -> list[dict]:
    rng = random.Random(seed)
    candidates = [i for i in pool if eligible(i)]
    rng.shuffle(candidates)
    picked: dict[str, dict] = {}
    per_file: Counter[str] = Counter()
    for feature, quota in quotas.items():
        got = 0
        for item in candidates:
            if got == quota:
                break
            path = item["source"]["path"]
            if (
                item["id"] in picked
                or feature not in item["features"]
                or per_file[path] >= PER_FILE
            ):
                continue
            picked[item["id"]] = item
            per_file[path] += 1
            got += 1
    return sorted(
        picked.values(), key=lambda i: (i["source"]["path"], int(i["id"].rsplit("#", 1)[1]))
    )
