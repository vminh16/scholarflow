"""Corpus-wide parse quality: defect classes, not single pages.

usage: uv run python experiments/figures/corpus_metrics.py OUT.json PDF [PDF ...]
Each book goes through PdfParser().parse, the same parser load_book uses.
"""

import json
import re
import subprocess
import sys
import time
from collections import defaultdict

from scholarflow.adapters.pdf_parser import PdfParser

TAG = re.compile(r"<[mcr]\d+/>")


def unbalanced(value: str) -> bool:
    """Literal brackets in reconstructed inline math must nest and close."""
    stack = []
    for ch in value:
        if ch in "([":
            stack.append(ch)
        elif ch in ")]":
            if not stack or stack.pop() != {")": "(", "]": "["}[ch]:
                return True
    return bool(stack)


def overlapping_display_crops(blocks) -> int:
    """Count displays intersecting any other crop, once per display, on its page.

    Positive area is required: shared edges are not overlaps. Figures are included
    as neighbors; prose bounding boxes can legitimately enclose floating graphics.
    """
    pages = defaultdict(list)
    for block in blocks:
        if block.kind.value in ("figure", "display_math"):
            pages[block.page].append(block)
    count = 0
    for crops in pages.values():
        for block in crops:
            if block.kind.value != "display_math":
                continue
            x0, y0, x1, y1 = block.bbox
            count += any(
                other is not block
                and min(x1, other.bbox[2]) > max(x0, other.bbox[0])
                and min(y1, other.bbox[3]) > max(y0, other.bbox[1])
                for other in crops
            )
    return count


def peak_rss_mib() -> float | None:
    try:
        import resource  # Unix only
    except ImportError:
        return None
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)


def metrics(path: str) -> dict:
    t = time.perf_counter()
    blocks = PdfParser().parse(path).blocks
    secs = time.perf_counter() - t
    text = [b for b in blocks if b.kind.value == "text"]
    words = [TAG.sub(" x ", b.text).split() for b in text]
    n = max(len(text), 1)
    # a paragraph that starts lower-case continues a sentence cut by a page, column or figure
    prev = {b.index: blocks[i - 1].kind.value if i else "" for i, b in enumerate(blocks)}
    lower = [b for b in text if re.match(r"[a-z]", b.text)]
    # after a display equation ("where x is ...") the sentence legitimately continues
    mid = sum(prev[b.index] != "display_math" for b in lower)
    # tick labels, legends, panel titles: few words, mostly digits/symbols, no sentence end
    label = sum(
        len(w) <= 4 and not b.text.rstrip().endswith((".", "?", "!", ":"))
        for b, w in zip(text, words, strict=True)
    )
    code = [b for b in blocks if b.kind.value == "code"]
    latex_code = sum("\\" in b.text or "{}^" in b.text for b in code)
    crops = [b for b in blocks if b.kind.value in ("figure", "display_math")]
    sliver = sum((b.bbox[3] - b.bbox[1]) < 0.012 or (b.bbox[2] - b.bbox[0]) < 0.03 for b in crops)
    inline = [s for b in blocks for s in b.spans.values() if s.kind.value == "m"]
    broken = sum(unbalanced(s.value) for s in inline)
    return {
        "peak_rss_mib": peak_rss_mib(),
        "inline_math_runs": len(inline),
        "inline_unbalanced": broken,
        "inline_unbalanced_pct": round(100 * broken / max(len(inline), 1), 2),
        "parse_s": round(secs, 1),
        "text": len(text),
        "mid_sentence_pct": round(100 * mid / n, 1),
        "after_equation_pct": round(100 * (len(lower) - mid) / n, 1),
        "label_fragment_pct": round(100 * label / n, 1),
        "code": len(code),
        "code_with_latex": latex_code,
        "figures": sum(b.kind.value == "figure" for b in blocks),
        "display_math": sum(b.kind.value == "display_math" for b in blocks),
        "sliver_crops": sliver,
        "overlapping_display_crops": overlapping_display_crops(crops),
    }


if __name__ == "__main__":
    if sys.argv[1] == "--one":
        print(json.dumps(metrics(sys.argv[2])))
        sys.exit(0)
    out, paths = sys.argv[1], sys.argv[2:]
    result = {}
    for p in paths:
        result[p.rsplit("/", 1)[-1]] = m = json.loads(
            subprocess.check_output([sys.executable, __file__, "--one", p])
        )
        print(f"{p.rsplit('/', 1)[-1][:40]:40} {m}", flush=True)
    with open(out, "w") as f:
        json.dump(result, f, indent=1)
