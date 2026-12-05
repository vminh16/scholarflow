# ScholarFlow

Mở sách kỹ thuật tiếng Anh và **đọc ngay bằng tiếng Việt**: offline, miễn phí, chỉ cần CPU, không vỡ công thức, thuật ngữ đúng ngữ cảnh.

> Trạng thái: **v0.1 chạy được** (reader local, sách PDF số một cột). Model mặc định **Qwen3-4B-Instruct-2507** trên CPU ([benchmark](benchmark/results/cpu/README.md); bản dịch tham chiếu do LLM soạn và biên tập, **chưa duyệt tay**, chưa có COMET).
> Tài liệu: **[01 Sản phẩm](docs/01-product.md)** (bài toán, pain point đã kiểm chứng, giải pháp, scope) · **[02 Kiến trúc](docs/02-architecture.md)** (cấu trúc, pattern, API) · **[03 Nghiên cứu & đánh giá](docs/03-research-and-evaluation.md)** (cơ sở nghiên cứu, engine, benchmark, license) · **[04 Giải pháp](docs/04-solution.md)** (phương pháp và căn cứ paper cho từng phiên bản).

## Vì sao làm

Thí nghiệm trên sách *Deep Learning* (Goodfellow), với pdf2zh-next (BabelDOC) và bilingual_book_maker, cho thấy các lỗi sau ([FINDINGS](experiments/tool-eval/FINDINGS.md)):

- Công thức trong dòng vỡ: `W⁽ⁱ⁾` thành `W()` cộng một chữ `i` lạc dòng.
- Tiếng Việt bị ngắt dòng giữa âm tiết: "tầ / ng".
- Thuật ngữ sai và được glossary tự động nhân ra cả cuốn: "Feedforward" → "Hồi Tiếp", "regularization term" → "thuật ngữ điều chỉnh".
- Phải có API key, và phải đợi dịch xong cả file mới đọc được.

## Hướng giải (v0.1)

Reader web chạy local: PDF gốc ở bên trái, bản tiếng Việt reflow (KaTeX) ở bên phải. Đoạn đang đọc được **dịch trước tiên**, chữ hiện dần (streaming), và vài trang kế tiếp được dịch sẵn. Model chạy local trên CPU (llama.cpp), glossary 3 tầng có kiểm duyệt, kiểm lỗi tự động rồi dịch lại. Chi tiết ở [01](docs/01-product.md).

## Cấu trúc repo

Chi tiết các lớp, design pattern và API ở **[docs/02-architecture.md](docs/02-architecture.md)**.

```
src/scholarflow/
  core/        # lõi thuần logic: models, ports, tags, glossary, qa, pipeline, scheduler, events
  adapters/    # PyMuPDF parser, LLM kiểu OpenAI (llama.cpp/Ollama/cloud), translator giả, cache SQLite
  api/         # FastAPI: REST + SSE, serve UI
  cli.py       # composition root: `scholarflow open book.pdf`
  data/        # glossary hạt giống Toán/ML Anh→Việt
web/           # reader UI: Vite + React + TypeScript (PDF.js, KaTeX)
benchmark/     # benchmark EN→VI: đặc tả, chuẩn dịch, dữ liệu (python -m scholarflow.bench)
tests/         # pytest
docs/          # 01 sản phẩm · 02 kiến trúc · 03 nghiên cứu & đánh giá · 04 giải pháp · research/ báo cáo audit + ghi chú nguồn
experiments/   # tool-eval: thí nghiệm với tool có sẵn (FINDINGS.md)
```

## Dùng

Cần Python 3.11+, [uv](https://docs.astral.sh/uv/), Node 20+ (để build UI) và [llama.cpp](https://github.com/ggml-org/llama.cpp) (`llama-server`).

```bash
make install && make build      # cài phụ thuộc, build reader UI vào package

# 1. đặt model vào ~/.cache/scholarflow/models (mặc định scholarflow-qwen3.5-0.8b-sft-v2-Q4_K_M.gguf);
#    `scholarflow open` tự chạy llama-server. Nếu tự chạy, giữ các cờ chặn RAM tăng dần và tắt thinking:
llama-server -m scholarflow-qwen3.5-0.8b-sft-v2-Q4_K_M.gguf -t 6 -c 4096 --port 8080 \
  --no-repack --cache-ram 0 --ctx-checkpoints 1 --reasoning-budget 0

# 2. mở sách: trình duyệt tự mở http://127.0.0.1:8765
uv run scholarflow open book.pdf
```

- Đoạn đang đọc được dịch trước, chữ hiện dần; vài trang kế tiếp được dịch sẵn. Bản dịch được cache trong `~/.cache/scholarflow`, mở lại là có ngay.
- **Thuật ngữ** (nút trên thanh công cụ): sửa cách dịch một thuật ngữ, chỉ những đoạn chứa nó được dịch lại.
- Endpoint khác kiểu OpenAI (Ollama, API cloud): `--base-url … --model …`, khóa API qua `SCHOLARFLOW_LLM_API_KEY` (xem `.env.example`).
- Không có model: `--backend fake` chạy bản dịch giả để thử giao diện.
- Giới hạn v0.1: PDF số một cột (chưa hỗ trợ hai cột, sách scan); lần mở đầu một cuốn 800 trang mất ~20 s để phân tích.

## Phát triển

```bash
make test      # pytest + typecheck UI
make lint      # ruff
make dev-api BOOK=path/to.pdf   # backend với translator giả
make dev-web                    # UI hot reload, proxy /api sang dev-api
```

Trạng thái từng module ở [02 §10](docs/02-architecture.md#10-trạng-thái-từng-module).

## Giấy phép

[AGPL-3.0](LICENSE).
