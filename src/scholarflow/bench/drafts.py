"""Export prompt batches for frontier chatbots, and import their JSON answers as drafts."""

import json
import re
from pathlib import Path

from scholarflow.core.glossary import Policy, Term
from scholarflow.core.models import Block, BlockKind
from scholarflow.core.qa import check

BATCH_SIZE = 20
_JSON_ARRAY = re.compile(r"\[\s*\{.*\}\s*\]", re.S)

INSTRUCTIONS = """## Nhiệm vụ

Dịch trường `en` của từng mục sang tiếng Việt theo đúng hướng dẫn ở trên.
- `terms`: glossary bắt buộc cho mục đó (`render` là dạng phải xuất hiện).
- `context`: chỉ để hiểu nghĩa, KHÔNG dịch.
- Giữ mọi thẻ `<m1/>`, `<c1/>`, `<r1/>` đúng một lần.

Trả về DUY NHẤT một mảng JSON, không kèm lời giải thích, theo dạng:
```json
[{"id": "...", "vi": "..."}]
```
"""


def _term(t: dict) -> Term:
    return Term(t["source"], t["target"], Policy(t["policy"]))


def export_batches(
    items: list[dict], guidelines: str, out_dir: Path, only_todo: bool = True
) -> list[Path]:
    todo = [i for i in items if not (only_todo and i["vi_draft"])]
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for n in range(0, len(todo), BATCH_SIZE):
        batch = [
            {
                "id": i["id"],
                "kind": i["kind"],
                "section": i["section"],
                "en": i["en"],
                "terms": [
                    {"source": t["source"], "render": _term(t).rendering()} for t in i["terms"]
                ],
                "context": {k: v for k, v in i["context"].items() if v and k != "image"},
            }
            for i in todo[n : n + BATCH_SIZE]
        ]
        path = out_dir / f"batch_{n // BATCH_SIZE + 1:02d}.md"
        payload = json.dumps(batch, ensure_ascii=False, indent=1)
        path.write_text(
            f"{guidelines}\n\n{INSTRUCTIONS}\n## Dữ liệu\n\n```json\n{payload}\n```\n",
            encoding="utf-8",
        )
        paths.append(path)
    return paths


def parse_answer(text: str) -> list[dict]:
    """Pull the JSON array out of a chatbot reply (tolerates code fences and chatter)."""
    m = _JSON_ARRAY.search(text)
    if not m:
        raise ValueError("no JSON array found")
    data = json.loads(m.group(0))
    if not all(isinstance(d, dict) and "id" in d and "vi" in d for d in data):
        raise ValueError('every element needs "id" and "vi"')
    return data


def draft_issues(item: dict, vi: str) -> list[str]:
    block = Block(item["id"], 0, 0, BlockKind.TEXT, (0, 0, 1, 1), item["en"])
    return check(block, vi, [_term(t) for t in item["terms"]])


def import_answers(items: list[dict], answer_files: list[Path]) -> dict[str, int]:
    by_id = {i["id"]: i for i in items}
    stats = {"imported": 0, "unknown_id": 0, "with_issues": 0, "bad_files": []}
    for f in answer_files:
        try:
            answers = parse_answer(f.read_text(encoding="utf-8"))
        except ValueError as exc:  # one bad reply must not block the other batches
            stats["bad_files"].append(f"{f.name}: {exc}")
            continue
        for d in answers:
            item = by_id.get(d["id"])
            if item is None:
                stats["unknown_id"] += 1
                continue
            item["vi_draft"] = d["vi"].strip()
            item["draft_issues"] = draft_issues(item, item["vi_draft"])
            stats["imported"] += 1
            stats["with_issues"] += bool(item["draft_issues"])
    return stats


def apply_revisions(items: list[dict], revisions: list[dict], by: str) -> dict:
    """Replace drafts with an editing pass {id, vi, changed, notes}; keep history.

    A revision that breaks QA (lost tag, missing glossary term) is rejected so an edit for
    fluency can never make a draft worse on the hard constraints.
    """
    by_id = {i["id"]: i for i in items}
    stats = {"changed": 0, "unchanged": 0, "rejected_qa": [], "meaning_notes": 0}
    for r in revisions:
        item = by_id.get(r["id"])
        if item is None or not item["vi_draft"]:
            continue
        vi = r["vi"].strip()
        if r.get("notes"):
            item["revision_notes"] = r["notes"]
            stats["meaning_notes"] += r["notes"].startswith("NGHĨA")
        if vi == item["vi_draft"]:
            stats["unchanged"] += 1
            continue
        if issues := draft_issues(item, vi):
            stats["rejected_qa"].append(f"{item['id']}: {issues}")
            continue
        item.setdefault("draft_history", []).append(item["vi_draft"])
        item["vi_draft"], item["draft_by"] = vi, by
        item["draft_issues"] = []
        stats["changed"] += 1
    return stats


def apply_review(items: list[dict], review: list[dict]) -> int:
    """Merge the review page's export: {id, vi, status, notes} -> gold fields."""
    by_id = {i["id"]: i for i in items}
    n = 0
    for r in review:
        item = by_id.get(r["id"])
        if item is None or r.get("status") not in ("ok", "edited", "rejected"):
            continue
        item["vi"] = r["vi"].strip() if r["status"] != "rejected" else None
        item["review"] = {"status": r["status"], "by": r.get("by"), "notes": r.get("notes", "")}
        n += 1
    return n
