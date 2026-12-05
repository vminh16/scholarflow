"""CPU model benchmark (docs/04 v0.0 S0.2): speed + quality against the gold set.

Each GGUF model is served by its own `llama-server` process and translated with the app's real
prompt (core.pipeline), single attempt, so the numbers measure the model, not the retry loop.
"""

import asyncio
import json
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import httpx
from sacrebleu.metrics import CHRF

from scholarflow.adapters.llm_openai import OpenAICompatTranslator
from scholarflow.adapters.sqlite_cache import MemoryCache
from scholarflow.config import available_ram_mb
from scholarflow.core.events import EventBus
from scholarflow.core.glossary import Glossary, Policy, Term, parse_terms
from scholarflow.core.models import Block, BlockKind
from scholarflow.core.pipeline import SYSTEM_PROMPT, TranslationService, build_user_prompt
from scholarflow.core.scheduler import ReadingScheduler
from scholarflow.core.tags import strip_tags, tag_problems

# calques observed in experiments/tool-eval/FINDINGS.md: (English cue, wrong Vietnamese)
CALQUES = [
    (r"\bterms?\b", r"thuật ngữ"),
    (r"\bproduct\b", r"sản phẩm"),
    (r"differentiation", r"phân biệt"),
    (r"feed-?forward", r"hồi tiếp|hồi quy"),
    (r"likelihood", r"xác suất tối đa"),
]


@dataclass
class Result:
    id: str
    hyp: str
    ttft_s: float
    gen_tokens: int
    gen_tps: float
    prompt_tps: float


def subset(items: list[dict], every: int) -> list[dict]:
    return items[::every]


def _term(t: dict) -> Term:
    return Term(t["source"], t["target"], Policy(t["policy"]))


def _messages(item: dict) -> list[dict]:
    block = Block(item["id"], 0, 0, BlockKind.TEXT, (0, 0, 1, 1), item["en"])
    prev = (
        Block("prev", 0, 0, BlockKind.TEXT, (0, 0, 1, 1), item["context"]["prev"])
        if item["context"]["prev"]
        else None
    )
    user = build_user_prompt(block, prev, [_term(t) for t in item["terms"]], [])
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


def require_ram_mb(min_mb: int = 3500) -> int:
    avail = available_ram_mb()
    if min_mb > 0 and avail < min_mb:
        raise RuntimeError(
            f"Insufficient available RAM ({avail} MiB < {min_mb} MiB required for llama-server); "
            "close other tasks first or pass --min-ram-mb 0"
        )
    return avail


class LlamaServer:
    def __init__(
        self,
        binary: Path,
        model: Path,
        port: int,
        threads: int,
        ctx: int = 4096,
        min_ram_mb: int = 3500,
    ):
        self.cmd = [
            str(binary),
            "-m",
            str(model),
            "--port",
            str(port),
            "-t",
            str(threads),
            "-c",
            str(ctx),
            "--no-webui",
            "-np",
            "1",
            # weights stay in the mmapped file (page cache the kernel can reclaim) instead of a 1.7 GB
            # private copy: anon RSS 2362 -> 679 MB at the same speed (docs/04 v0.1.2, measured)
            "--no-repack",
            # Short single-shot prompts do not justify retaining host prompt states.
            "--cache-ram",
            "0",
            # Hybrid models have large recurrent checkpoints: retain at most one per slot.
            "--ctx-checkpoints",
            "1",
            # Qwen3.5 templates think by default: 400 hidden tokens and no answer vs 25 tokens (measured)
            "--reasoning-budget",
            "0",
        ]
        self.url = f"http://127.0.0.1:{port}"
        self.min_ram_mb = min_ram_mb

    def __enter__(self):
        require_ram_mb(self.min_ram_mb)
        # log to a file: an unread PIPE fills up and blocks the server
        self.log = tempfile.NamedTemporaryFile("w+", prefix="llama-server-", suffix=".log")
        try:
            self.proc = subprocess.Popen(self.cmd, stdout=self.log, stderr=subprocess.STDOUT)
            deadline = time.time() + 300
            while time.time() < deadline:
                if self.proc.poll() is not None:
                    self.log.seek(0)
                    raise RuntimeError(self.log.read()[-800:])
                try:
                    if httpx.get(f"{self.url}/health", timeout=2).status_code == 200:
                        return self
                except httpx.HTTPError:
                    pass
                time.sleep(1)
            raise TimeoutError("llama-server did not become healthy")
        except BaseException:
            if hasattr(self, "proc"):
                self.__exit__(None, None, None)
            else:
                self.log.close()
            raise

    def __exit__(self, *exc):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.log.close()

    def translate(self, item: dict) -> Result:
        body = {
            "messages": _messages(item),
            "stream": True,
            "temperature": 0.1,
            "max_tokens": 1024,
            "chat_template_kwargs": {
                "enable_thinking": False
            },  # Qwen3 hybrid: translation needs no reasoning
            "timings_per_token": False,
        }
        t0, ttft, out, timings = time.perf_counter(), None, "", {}
        with httpx.stream("POST", f"{self.url}/v1/chat/completions", json=body, timeout=600) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                    continue
                d = json.loads(line[5:])
                timings = d.get("timings") or timings
                choices = d.get("choices") or []
                if choices and (c := (choices[0].get("delta") or {}).get("content")):
                    ttft = ttft if ttft is not None else time.perf_counter() - t0
                    out += c
        out = re.sub(r"<think>.*?</think>", "", out, flags=re.S).strip()
        return Result(
            item["id"],
            out,
            ttft or 0.0,
            timings.get("predicted_n", 0),
            timings.get("predicted_per_second", 0.0),
            timings.get("prompt_per_second", 0.0),
        )


def translate_ct2(model_dir: Path, items: list[dict], threads: int) -> list[Result]:
    """opus-mt (Marian) via CTranslate2: tags go through as plain text; that is part of the test."""
    import ctranslate2
    import sentencepiece as spm

    tr = ctranslate2.Translator(str(model_dir), device="cpu", intra_threads=threads)
    sp_src = spm.SentencePieceProcessor(model_file=str(model_dir / "source.spm"))
    sp_tgt = spm.SentencePieceProcessor(model_file=str(model_dir / "target.spm"))
    results = []
    for it in items:
        t0 = time.perf_counter()
        toks = sp_src.encode(it["en"], out_type=str) + ["</s>"]
        hyp_toks = tr.translate_batch([toks], beam_size=2, max_decoding_length=512)[0].hypotheses[0]
        dt = time.perf_counter() - t0
        results.append(
            Result(it["id"], sp_tgt.decode(hyp_toks), dt, len(hyp_toks), len(hyp_toks) / dt, 0.0)
        )
    return results


def score(items: list[dict], results: list[Result]) -> dict:
    by_id = {i["id"]: i for i in items}
    hyps = [r.hyp for r in results]
    refs = [by_id[r.id]["vi"] for r in results]
    chrf = CHRF(word_order=2).corpus_score(hyps, [refs]).score
    tag_ok = sum(not tag_problems(by_id[r.id]["en"], r.hyp) for r in results)
    terms = [(t, r.hyp) for r in results for t in map(_term, by_id[r.id]["terms"])]
    term_ok = sum(t.expected().lower() in hyp.lower() for t, hyp in terms)
    calques = sum(
        bool(re.search(en, by_id[r.id]["en"], re.I) and re.search(vi, r.hyp, re.I))
        for r in results
        for en, vi in CALQUES
    )
    ratios = [len(strip_tags(r.hyp)) / max(1, len(strip_tags(by_id[r.id]["vi"]))) for r in results]
    return {
        "n": len(results),
        "chrF++": round(chrf, 1),
        "tags_exact_%": round(100 * tag_ok / len(results), 1),
        "terms_%": round(100 * term_ok / len(terms), 1) if terms else None,
        "calques": calques,
        "omission_len<0.6": sum(x < 0.6 for x in ratios),
        "addition_len>1.6": sum(x > 1.6 for x in ratios),  # e.g. also translated the context
        "ttft_med_s": round(sorted(r.ttft_s for r in results)[len(results) // 2], 2),
        "gen_tok_s_med": round(sorted(r.gen_tps for r in results)[len(results) // 2], 1),
        "prompt_tok_s_med": round(sorted(r.prompt_tps for r in results)[len(results) // 2], 1),
    }


def measure_ttfp(
    pdf: Path,
    translator=None,
    base_url: str = "http://127.0.0.1:8080/v1",
    model: str = "local",
    data_dir: Path | None = None,
) -> dict:
    """Measure book load + streaming time-to-first-token for one representative paragraph."""
    from scholarflow.cli import SEED_GLOSSARY, load_book

    t0 = time.perf_counter()
    if data_dir is None:
        with tempfile.TemporaryDirectory() as tmp:
            book = load_book(pdf, Path(tmp))
    else:
        book = load_book(pdf, data_dir)
    load_s = time.perf_counter() - t0

    translatable = [b for b in book.blocks if b.kind.translatable]
    if not translatable:
        raise RuntimeError(f"no translatable blocks found in {pdf}")
    target = next((b for b in translatable if len(b.text) >= 200), translatable[0])

    seed = parse_terms(json.loads(SEED_GLOSSARY.read_text("utf-8")))
    own_translator = translator is None
    tr = OpenAICompatTranslator(base_url, model) if own_translator else translator
    service = TranslationService(tr, MemoryCache(), Glossary(seed))
    bus = EventBus()
    scheduler = ReadingScheduler(book, service, bus)

    async def _run() -> tuple[float, float, str, str]:
        sub = bus.subscribe()
        t_start = time.perf_counter()
        scheduler.set_focus(target.index)
        scheduler.start()
        ttfp_s: float | None = None
        try:
            async for event in sub:
                if event.get("id") != target.id:
                    continue
                if event["type"] == "delta" and ttfp_s is None:
                    ttfp_s = time.perf_counter() - t_start
                elif event["type"] == "done":
                    done_s = time.perf_counter() - t_start
                    return (
                        ttfp_s if ttfp_s is not None else done_s,
                        done_s,
                        str(event["status"]),
                        str(event["text"]),
                    )
        finally:
            await sub.aclose()
            await scheduler.stop()
            if own_translator and (close := getattr(tr, "aclose", None)):
                await close()
        raise RuntimeError(f"event stream ended before {target.id} finished")

    ttfp_s, done_s, status, text = asyncio.run(_run())
    return {
        "book": book.title,
        "block_id": target.id,
        "words_en": len(target.text.split()),
        "load_book_s": round(load_s, 3),
        "ttfp_s": round(ttfp_s, 3),
        "done_s": round(done_s, 3),
        "status": status,
        "chars_vi": len(text),
    }
