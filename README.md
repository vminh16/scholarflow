# ScholarFlow

Mở sách kỹ thuật tiếng Anh và **đọc ngay bằng tiếng Việt**. App chạy trên máy bạn, dùng được với CPU yếu, giữ nguyên công thức, hình và pseudo-code, thuật ngữ nhất quán.

PDF gốc hiện bên trái, bản tiếng Việt bên phải. Đoạn bạn đang xem được dịch trước, chữ hiện dần, và vài trang kế tiếp được dịch sẵn. Bộ dịch là mô hình [ScholarFlow 0.8B](https://huggingface.co/mixp123/scholarflow-qwen3.5-0.8b-sft-v2-gguf), fine-tune từ Qwen3.5-0.8B và chạy bằng [llama.cpp](https://github.com/ggml-org/llama.cpp). Có GPU thì app dùng GPU (Vulkan), không có thì dùng CPU.

## Cài đặt

**Ubuntu / Debian (x86_64)**

```bash
curl -fsSL https://raw.githubusercontent.com/vminh16/scholarflow/main/scripts/install.sh | sh
```

**Windows 10/11 (x64)**, trong PowerShell, không cần quyền admin:

```powershell
irm https://raw.githubusercontent.com/vminh16/scholarflow/main/scripts/install.ps1 | iex
```

Lần mở đầu tiên, app hỏi có cho kiểm tra GPU không, rồi tải mô hình dịch (535 MB, một lần, tải tiếp được nếu mất mạng). Sau đó app dùng hoàn toàn offline. Bộ cài nằm ở [Releases](https://github.com/vminh16/scholarflow/releases).

Yêu cầu: khoảng 2 GB RAM trống. Một đoạn văn mất khoảng 2–3 s trên CPU laptop, dưới 0,5 s trên GPU rời.

## Dùng

- **Mở file PDF…** hoặc chọn từ "Đọc gần đây". Lần đầu mở một cuốn dày, app cần khoảng 30 s để phân tích; các lần sau mở ngay.
- **Song ngữ / Tiếng Việt**: hiện bản gốc cạnh bản dịch, hoặc chỉ bản dịch.
- **Dịch trước cả chương**: dịch sẵn chương đang đọc trong lúc bạn đọc.
- **Thuật ngữ** (📖): sửa cách dịch một thuật ngữ; chỉ những đoạn chứa nó được dịch lại.
- Bản dịch được lưu lại, mở lại sách là có ngay.

Giới hạn hiện tại: PDF có lớp chữ (chưa hỗ trợ sách scan); dịch Anh → Việt là chính.

## Cấu trúc

```
src/scholarflow/
  core/        logic thuần: models, tags, glossary, kiểm lỗi, pipeline dịch, scheduler theo vùng đang đọc
  adapters/    PDF parser (PyMuPDF), llama-server, LLM kiểu OpenAI, cache SQLite
  api/         FastAPI: REST + SSE cho trình đọc
  desktop/     chế độ desktop: cài đặt lần đầu, tải mô hình, chọn GPU, mở/đóng sách
  cli.py       `scholarflow open book.pdf` và `scholarflow desktop`
web/           giao diện React + TypeScript (PDF.js, KaTeX)
desktop/       vỏ Tauri v2 (Rust) và script đóng gói
tests/         pytest
docs/          sản phẩm, kiến trúc, nghiên cứu, giải pháp
```

Kiến trúc chi tiết: [docs/02-architecture.md](docs/02-architecture.md).

## Phát triển

Cần Python 3.11+, [uv](https://docs.astral.sh/uv/), Node 20+, và `llama-server` trong PATH.

```bash
make install && make build                 # phụ thuộc + build giao diện vào package Python
uv run scholarflow open book.pdf           # mở sách trong trình duyệt (http://127.0.0.1:8765)
uv run scholarflow desktop --port 8799     # backend chế độ desktop, mở http://127.0.0.1:8799
make test                                  # pytest + typecheck + test UI
make dev-api BOOK=book.pdf                 # backend với bản dịch giả (không cần mô hình)
make dev-web                               # UI hot reload
```

Mô hình mặc định nằm ở `~/.cache/scholarflow/models/`. Có thể dùng endpoint kiểu OpenAI khác (Ollama, API cloud) với `--base-url … --model …` (xem `.env.example`).

**App desktop** (Tauri v2): cần Rust, cộng thêm trên Linux các gói `libwebkit2gtk-4.1-dev libgtk-3-dev librsvg2-dev libayatana-appindicator3-dev libxdo-dev patchelf`.

```bash
uv sync --group packaging
uv run python desktop/scripts/prepare_resources.py   # llama.cpp (ghim phiên bản) + backend PyInstaller
cd desktop && npm ci && npx tauri build              # ra .deb (Linux) hoặc setup .exe (Windows)
```

Chạy thử vỏ desktop với backend đang chạy sẵn: `SCHOLARFLOW_DEV_URL=http://127.0.0.1:8799 npx tauri dev`.

Bộ cài được build trên GitHub Actions ([.github/workflows/desktop.yml](.github/workflows/desktop.yml)) khi đẩy một tag `v*`.

## Giấy phép

Mã nguồn: [AGPL-3.0](LICENSE). Mô hình: Apache-2.0, theo mô hình gốc Qwen3.5.
