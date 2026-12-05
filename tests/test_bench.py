import json

import pymupdf
import pytest

pytest.importorskip("sacrebleu", reason="benchmark extras: uv sync --group bench")

from scholarflow.adapters import llama_server
from scholarflow.adapters.llm_fake import FakeTranslator
from scholarflow.bench import cpu_eval, d2l, drafts, review_page
from scholarflow.bench.sample import sample
from scholarflow.core.glossary import Glossary, Term

MD = """# Backprop
:label:`sec_backprop`

Let the input be $\\mathbf{x}\\in \\mathbb{R}^d$ and see :numref:`fig_x`,
using `relu` as in the [post](https://example.com). [**It costs \\$125,000**] in $\\$$ terms.

$$\\mathbf{z}= \\mathbf{W} \\mathbf{x},$$
:eqlabel:`eq_z`

```{.python .input}
x = 1  # $not math$
```

:begin_tab:`pytorch`
Framework-specific prose is skipped.
:end_tab:

![A computational graph.](../img/forward.svg)

* First item with the regularization term.
"""


def test_parse_and_mask(tmp_path):
    (tmp_path / "chapter_x").mkdir()
    (tmp_path / "chapter_x" / "a.md").write_text(MD)
    items = d2l.extract(
        tmp_path, "abc1234def", Glossary([Term("regularization term", "số hạng chính quy hóa")])
    )
    kinds = [i["kind"] for i in items]
    assert kinds == ["heading", "text", "figure_caption", "list_item"]
    text = items[1]
    assert text["en"] == (
        "Let the input be <m1/> and see <r1/>, using <c1/> as in the post. "
        "**It costs $125,000** in <m2/> terms."
    )
    assert text["spans"]["<m2/>"]["value"] == "\\$"
    assert text["spans"]["<m1/>"]["value"] == "\\mathbf{x}\\in \\mathbb{R}^d"
    assert text["context"]["display_math"] == ["\\mathbf{z}= \\mathbf{W} \\mathbf{x},"]
    assert set(text["features"]) == {"math", "near_display", "ref_code", "polysemy"}  # "terms"
    assert items[2]["context"]["image"].endswith("/abc1234def/img/forward.svg")
    assert items[3]["terms"][0]["source"] == "regularization term"
    assert not any("Framework" in i["en"] or "not math" in i["en"] for i in items)


def _item(i, features, path="p.md", en="x" * 80):
    return {
        "id": f"d2l/{path}#{i}",
        "kind": "text",
        "en": en,
        "features": features,
        "source": {"path": path},
    }


def test_sample_respects_quotas_and_per_file_cap():
    pool = [_item(i, ["math"], path=f"f{i % 10}.md") for i in range(100)]
    got = sample(pool, quotas={"math": 25})
    assert len(got) == 25
    assert max(sum(g["source"]["path"] == f"f{k}.md" for g in got) for k in range(10)) <= 3


def test_import_flags_lost_tags_and_glossary():
    item = {
        "id": "a",
        "en": "the regularization term <m1/>",
        "terms": [
            {
                "source": "regularization term",
                "target": "số hạng chính quy hóa",
                "policy": "TRANSLATE",
            }
        ],
        "vi_draft": None,
    }
    assert drafts.parse_answer('ok:\n```json\n[{"id": "a", "vi": "thuật ngữ"}]\n```') == [
        {"id": "a", "vi": "thuật ngữ"}
    ]
    issues = drafts.draft_issues(item, "thuật ngữ điều chỉnh")
    assert "missing <m1/>" in issues and any("số hạng" in x for x in issues)


def test_revisions_keep_history_and_reject_qa_breaks():
    items = [
        {"id": "a", "en": "x <m1/> y", "terms": [], "vi_draft": "được x <m1/> bởi y"},
        {"id": "b", "en": "x <m1/> y", "terms": [], "vi_draft": "x <m1/> y"},
    ]
    revs = [
        {"id": "a", "vi": "y <m1/> x", "changed": True, "notes": "NGHĨA: sai chủ ngữ"},
        {"id": "b", "vi": "x y", "changed": True, "notes": ""},  # lost the tag
    ]
    stats = drafts.apply_revisions(items, revs, by="t")
    assert stats["changed"] == 1 and stats["meaning_notes"] == 1 and len(stats["rejected_qa"]) == 1
    assert items[0]["vi_draft"] == "y <m1/> x" and items[0]["draft_history"] == [
        "được x <m1/> bởi y"
    ]
    assert items[1]["vi_draft"] == "x <m1/> y"


def test_review_page_escapes_script_end():
    html = review_page.build([{"id": "x", "en": "</script><b>", "spans": {}}])
    data = html.split('type="application/json">', 1)[1].split("</script>", 1)[0]
    assert json.loads(data.replace("<\\/", "</"))[0]["en"] == "</script><b>"


def test_ram_guard_refuses_when_available_memory_is_below_threshold(monkeypatch):
    monkeypatch.setattr(cpu_eval, "available_ram_mb", lambda: 800)
    with pytest.raises(RuntimeError, match=r"800 MiB.*3500 MiB"):
        cpu_eval.require_ram_mb(3500)


def test_measure_ttfp_end_to_end_with_fake_translator(tmp_path):
    para = (
        "Optimization methods iteratively refine candidate solutions over smooth objectives "
        "by evaluating directional derivatives at successive points along a continuous trajectory "
        "until a local stationary point is reached with high numerical accuracy on standard benchmark tasks."
    )
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    line, y = "", 100
    for word in para.split():
        if pymupdf.get_text_length(line + word, fontsize=11) > 440:
            page.insert_text((72, y), line.strip(), fontsize=11)
            line, y = "", y + 14
        line += word + " "
    page.insert_text((72, y), line.strip(), fontsize=11)
    pdf = tmp_path / "sample.pdf"
    doc.save(pdf)

    res = cpu_eval.measure_ttfp(pdf, translator=FakeTranslator(delay=0.005))
    assert res["load_book_s"] >= 0
    assert 0 < res["ttfp_s"] <= res["done_s"]
    assert res["status"] == "done"
    assert res["chars_vi"] > 0
    assert res["words_en"] >= 35


def test_llama_server_terminates_process_on_startup_timeout(monkeypatch, tmp_path):
    class FakeProc:
        def __init__(self):
            self.terminated = False
            self.waited = False

        def poll(self):
            return None

        def terminate(self):
            self.terminated = True

        def wait(self, timeout=None):
            self.waited = True
            return 0

    proc = FakeProc()
    monkeypatch.setattr("scholarflow.config.available_ram_mb", lambda: 8000)
    monkeypatch.setattr(llama_server.subprocess, "Popen", lambda *a, **kw: proc)

    def _down(*a, **kw):
        raise llama_server.httpx.HTTPError("down")

    monkeypatch.setattr(llama_server.httpx, "get", _down)
    monkeypatch.setattr(llama_server.time, "sleep", lambda *a: None)
    times = iter([0.0, 0.0, 400.0])
    monkeypatch.setattr(llama_server.time, "time", lambda: next(times))

    srv = cpu_eval.LlamaServer(tmp_path / "llama-server", tmp_path / "m.gguf", 8091, 4)
    with pytest.raises(TimeoutError):
        srv.__enter__()
    assert proc.terminated and proc.waited and srv.log.closed


def test_llama_server_bounds_prompt_cache_and_hybrid_checkpoints(tmp_path):
    server = cpu_eval.LlamaServer(tmp_path / "llama-server", tmp_path / "m.gguf", 8091, 4)
    cmd = server.cmd
    assert cmd[cmd.index("--cache-ram") + 1] == "0"
    assert cmd[cmd.index("--ctx-checkpoints") + 1] == "1"
    assert cmd[cmd.index("--reasoning-budget") + 1] == "0"
    assert "--no-repack" in cmd and "--no-mmap" not in cmd
