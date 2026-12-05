"""`python -m scholarflow.bench <command>`: build the EN→VI ground-truth set."""

import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path

from scholarflow.bench import d2l, drafts, review_page
from scholarflow.bench.sample import sample
from scholarflow.core.glossary import Glossary, parse_terms

ROOT = Path(__file__).resolve().parents[3]
BENCH = ROOT / "benchmark"
DATA = BENCH / "data" / "public"
OUT = BENCH / "out"
SEED_GLOSSARY = ROOT / "src" / "scholarflow" / "data" / "glossary_seed.json"


def read_jsonl(p: Path) -> list[dict]:
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(p: Path, rows: list[dict]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m scholarflow.bench")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract", help="D2L Markdown -> pool.jsonl")
    e.add_argument("--src", type=Path, default=BENCH / ".cache" / "d2l-en")
    s = sub.add_parser("sample", help="pool.jsonl -> items.jsonl (stratified)")
    s.add_argument("--seed", type=int, default=13)
    sub.add_parser("export", help="items without draft -> prompt batches for chatbots")
    i = sub.add_parser("import", help="chatbot answers -> vi_draft")
    i.add_argument("answers", nargs="+", type=Path)
    v = sub.add_parser("revise", help="editing-pass JSON files -> replace drafts (QA-guarded)")
    v.add_argument("revisions", nargs="+", type=Path)
    v.add_argument("--by", required=True, help="who edited, e.g. claude-sonnet")
    sub.add_parser("review", help="write the offline review page")
    a = sub.add_parser("apply-review", help="review.json -> gold vi")
    a.add_argument("review_json", type=Path)
    sub.add_parser("stats")
    c = sub.add_parser("cpu-eval", help="translate the gold subset with local models on CPU, score")
    c.add_argument("models", nargs="+", help="name=path.gguf, or name=dir for a CTranslate2 model")
    c.add_argument("--every", type=int, default=4, help="use every N-th gold item (4 -> 63 items)")
    c.add_argument("--threads", type=int, default=6, help="physical cores")
    c.add_argument("--min-ram-mb", type=int, default=3500, help="abort if MemAvailable < this MiB")
    c.add_argument(
        "--llama-server", type=Path, default=BENCH / ".cache/llama.cpp/build/bin/llama-server"
    )
    t = sub.add_parser("ttfp", help="measure end-to-end TTFP on one PDF paragraph (RAM-guarded)")
    t.add_argument("pdf", type=Path)
    t.add_argument("--gguf", type=Path, default=None, help="GGUF model to launch via llama-server")
    t.add_argument("--base-url", default="http://127.0.0.1:8080/v1")
    t.add_argument("--model", default="local")
    t.add_argument("--threads", type=int, default=6, help="physical cores")
    t.add_argument("--min-ram-mb", type=int, default=3500, help="abort if MemAvailable < this MiB")
    t.add_argument(
        "--llama-server", type=Path, default=BENCH / ".cache/llama.cpp/build/bin/llama-server"
    )
    args = ap.parse_args()

    pool_p, items_p = DATA / "pool.jsonl", DATA / "items.jsonl"
    if args.cmd == "extract":
        commit = subprocess.check_output(
            ["git", "-C", str(args.src), "rev-parse", "HEAD"], text=True
        ).strip()
        glossary = Glossary(parse_terms(json.loads(SEED_GLOSSARY.read_text(encoding="utf-8"))))
        pool = d2l.extract(args.src, commit, glossary)
        write_jsonl(pool_p, pool)
        print(f"{len(pool)} units -> {pool_p.relative_to(ROOT)}")
    elif args.cmd == "sample":
        if items_p.exists() and any(r["vi_draft"] or r["vi"] for r in read_jsonl(items_p)):
            raise SystemExit("items.jsonl already has drafts/gold; refusing to resample over them")
        items = sample(read_jsonl(pool_p), seed=args.seed)
        write_jsonl(items_p, items)
        print(f"{len(items)} items -> {items_p.relative_to(ROOT)}")
    elif args.cmd == "export":
        guidelines = (BENCH / "guidelines.md").read_text(encoding="utf-8")
        paths = drafts.export_batches(read_jsonl(items_p), guidelines, OUT / "batches")
        print(f"{len(paths)} batches -> {(OUT / 'batches').relative_to(ROOT)}/")
    elif args.cmd == "import":
        items = read_jsonl(items_p)
        print(drafts.import_answers(items, args.answers))
        write_jsonl(items_p, items)
    elif args.cmd == "revise":
        items = read_jsonl(items_p)
        revs = [r for f in args.revisions for r in json.loads(f.read_text(encoding="utf-8"))]
        print(
            json.dumps(drafts.apply_revisions(items, revs, args.by), ensure_ascii=False, indent=1)
        )
        write_jsonl(items_p, items)
    elif args.cmd == "review":
        page = OUT / "review.html"
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(review_page.build(read_jsonl(items_p)), encoding="utf-8")
        print(f"open {page}")
    elif args.cmd == "apply-review":
        items = read_jsonl(items_p)
        n = drafts.apply_review(items, json.loads(args.review_json.read_text(encoding="utf-8")))
        write_jsonl(items_p, items)
        print(f"{n} reviewed items merged")
    elif args.cmd == "cpu-eval":
        from scholarflow.bench import cpu_eval  # heavy optional deps

        gold = [i for i in read_jsonl(items_p) if i["vi"]]
        items = cpu_eval.subset(gold, args.every)
        out_dir = BENCH / "results" / "cpu"
        summary_p = out_dir / "summary.json"
        summary = json.loads(summary_p.read_text("utf-8")) if summary_p.exists() else {}
        for spec in args.models:
            name, path = spec.split("=", 1)
            path = Path(path).expanduser()
            print(f"== {name}: {len(items)} items", flush=True)
            if path.is_dir():
                results = cpu_eval.translate_ct2(path, items, args.threads)
            else:
                try:
                    with cpu_eval.LlamaServer(
                        args.llama_server, path, 8091, args.threads, min_ram_mb=args.min_ram_mb
                    ) as srv:
                        results = []
                        for k, it in enumerate(items, 1):
                            results.append(srv.translate(it))
                            print(f"  {k}/{len(items)}", end="\r", flush=True)
                except RuntimeError as exc:
                    raise SystemExit(str(exc)) from None
            write_jsonl(out_dir / f"{name}.jsonl", [r.__dict__ for r in results])
            summary[name] = cpu_eval.score(items, results)
            print(name, summary[name], flush=True)
            summary_p.write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    elif args.cmd == "ttfp":
        from scholarflow.bench import cpu_eval

        if not args.pdf.is_file():
            raise SystemExit(f"not a file: {args.pdf}")
        try:
            if args.gguf is not None:
                with cpu_eval.LlamaServer(
                    args.llama_server,
                    args.gguf.expanduser(),
                    8091,
                    args.threads,
                    min_ram_mb=args.min_ram_mb,
                ) as srv:
                    res = cpu_eval.measure_ttfp(
                        args.pdf, base_url=f"{srv.url}/v1", model=args.model
                    )
            else:
                if args.min_ram_mb > 0:
                    cpu_eval.require_ram_mb(args.min_ram_mb)
                res = cpu_eval.measure_ttfp(args.pdf, base_url=args.base_url, model=args.model)
        except RuntimeError as exc:
            raise SystemExit(str(exc)) from None
        print(json.dumps(res, ensure_ascii=False, indent=1))
    elif args.cmd == "stats":
        items = read_jsonl(items_p)
        print("kinds:", dict(Counter(i["kind"] for i in items)))
        print("features:", dict(Counter(f for i in items for f in i["features"])))
        print("files:", len({i["source"]["path"] for i in items}))
        print(
            "draft:",
            sum(bool(i["vi_draft"]) for i in items),
            "| review:",
            dict(Counter(i["review"]["status"] for i in items)),
        )


if __name__ == "__main__":
    main()
