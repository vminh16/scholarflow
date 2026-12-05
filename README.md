<div align="center">

<img src="docs/assets/logo.svg" width="112" alt="ScholarFlow logo" />

# ScholarFlow

**Đọc sách kỹ thuật tiếng Anh bằng tiếng Việt, ngay khi mở sách.**<br />
Dịch trên máy bạn, không cần mạng, không cần GPU, không vỡ công thức.

[![Release](https://img.shields.io/github/v/release/vminh16/scholarflow?include_prereleases&label=release)](https://github.com/vminh16/scholarflow/releases)
[![Build](https://img.shields.io/github/actions/workflow/status/vminh16/scholarflow/desktop.yml?label=build)](https://github.com/vminh16/scholarflow/actions/workflows/desktop.yml)
[![Model](https://img.shields.io/badge/%F0%9F%A4%97%20model-ScholarFlow%200.8B-yellow)](https://huggingface.co/mixp123/scholarflow-qwen3.5-0.8b-sft-v2-gguf)
[![License](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE)

[Cài đặt](#cài-đặt) · [Tính năng](#tính-năng) · [Cách hoạt động](#cách-hoạt-động) · [Câu hỏi thường gặp](#câu-hỏi-thường-gặp) · [Phát triển](#phát-triển)

<img src="docs/assets/screenshot.png" width="900" alt="ScholarFlow: PDF gốc bên trái, bản tiếng Việt bên phải" />

</div>

## Vì sao có ScholarFlow

Dịch sách kỹ thuật bằng các công cụ phổ biến thường gặp mấy vấn đề: công thức vỡ (`W⁽ⁱ⁾` thành `W()`), thuật ngữ sai rồi bị lặp lại khắp cuốn sách, phải có API key, và phải chờ dịch xong cả file mới đọc được.

ScholarFlow làm khác: **trang bạn đang xem được dịch trước**, chữ hiện dần trong vài giây. Công thức, hình và pseudo-code được giữ nguyên từ bản gốc. Mọi thứ chạy trên máy bạn bằng một mô hình nhỏ đã fine-tune riêng cho sách kỹ thuật Anh → Việt.

## Tính năng

- 📖 **Đọc song song**: PDF gốc bên trái, bản tiếng Việt dàn lại bên phải, hai bên cuộn theo nhau.
- ⚡ **Dịch theo chỗ bạn đọc**: đoạn đang xem được dịch trước, vài trang kế tiếp được dịch sẵn. Nhảy trang thì trang mới được ưu tiên ngay.
- ∑ **Giữ nguyên công thức**: công thức trong dòng hiển thị bằng KaTeX; công thức riêng dòng, hình, bảng và khung thuật toán lấy từ bản gốc.
- 🔤 **Thuật ngữ nhất quán**: có sẵn bộ thuật ngữ Toán/ML; bạn sửa một thuật ngữ thì chỉ những đoạn chứa nó được dịch lại.
- 🔒 **Offline và riêng tư**: sau khi tải mô hình một lần, không có gì rời khỏi máy bạn.
- 💻 **Chạy được trên máy yếu**: CPU là đủ, mô hình chiếm khoảng 1 GB RAM. Có GPU thì nhanh hơn khoảng 6 lần.
- 💾 **Nhớ mọi thứ**: bản dịch, vị trí đang đọc, ghi chú và highlight được lưu lại; mở lại sách là có ngay.

## Cài đặt

| Hệ điều hành | Lệnh |
|---|---|
| **Ubuntu / Debian** (x86_64) | `curl -fsSL https://raw.githubusercontent.com/vminh16/scholarflow/main/scripts/install.sh \| sh` |
| **Windows 10/11** (x64), PowerShell | `irm https://raw.githubusercontent.com/vminh16/scholarflow/main/scripts/install.ps1 \| iex` |

Hoặc tải bộ cài trực tiếp ở [Releases](https://github.com/vminh16/scholarflow/releases).

**Lần mở đầu tiên:**

1. App hỏi có cho kiểm tra GPU không. Đồng ý thì app tìm card đồ họa phù hợp; không thì dùng CPU.
2. App tải mô hình dịch (535 MB, chỉ một lần). Mất mạng giữa chừng thì lần sau tải tiếp, không tải lại từ đầu.
3. Chọn file PDF và bắt đầu đọc.

## Cấu hình phần cứng

| | Tối thiểu | Khuyến nghị |
|---|---|---|
| RAM trống | 2 GB | 4 GB |
| CPU | x86_64, 4 nhân | 8 nhân |
| GPU | không cần | card rời có Vulkan, ≥ 1 GB VRAM |
| Đĩa | 1 GB | 2 GB |

Tốc độ đo được trên một laptop i5-11400H / RTX 2050: khoảng **2,7 s mỗi đoạn trên CPU** và **0,4 s mỗi đoạn trên GPU**.

## Cách hoạt động

```
 PDF ──► Parser (PyMuPDF) ──► đoạn văn · công thức · hình · bảng
                                   │
        bạn cuộn tới đâu ──► Scheduler: đoạn đang xem trước, trang kế tiếp sau
                                   │
                    Pipeline dịch: thuật ngữ ─► mô hình ─► kiểm lỗi ─► dịch lại nếu cần
                                   │                (llama.cpp, CPU hoặc Vulkan)
                                   ▼
              Trình đọc (React + PDF.js + KaTeX), chữ hiện dần qua SSE
```

- **Mô hình**: [ScholarFlow 0.8B](https://huggingface.co/mixp123/scholarflow-qwen3.5-0.8b-sft-v2-gguf), fine-tune từ Qwen3.5-0.8B, lượng tử hóa Q4_K_M.
- **App desktop**: vỏ [Tauri v2](https://v2.tauri.app/) dùng WebView sẵn có của hệ điều hành, nên nhẹ hơn nhiều so với Electron. Backend Python và llama.cpp nằm sẵn trong bộ cài.
- Chi tiết kiến trúc: [docs/02-architecture.md](docs/02-architecture.md).

## Câu hỏi thường gặp

<details>
<summary><b>Có cần CUDA, PyTorch hay card NVIDIA không?</b></summary>

Không. App dùng llama.cpp qua **Vulkan**, có sẵn trong driver đồ họa của NVIDIA, AMD và Intel. Không cài CUDA, không tải PyTorch. Không có GPU phù hợp thì app chạy trên CPU.
</details>

<details>
<summary><b>App chọn GPU như thế nào?</b></summary>

Chỉ khi bạn đồng ý, app liệt kê các GPU mà Vulkan nhìn thấy, rồi chọn **card rời** còn đủ bộ nhớ trống cho mô hình (khoảng 1 GB). GPU tích hợp (như Intel UHD) dùng chung RAM với máy nên bị bỏ qua: chạy trên đó không nhanh hơn CPU mà còn tranh RAM.
</details>

<details>
<summary><b>Dùng được với sách nào?</b></summary>

PDF có lớp chữ: sách giáo trình, bài báo khoa học, tài liệu kỹ thuật, kể cả một cột hay hai cột. Sách scan (chỉ có ảnh) chưa được hỗ trợ.
</details>

<details>
<summary><b>Chất lượng dịch thế nào?</b></summary>

Văn dịch trôi chảy, thuật ngữ nhất quán nhờ bộ thuật ngữ. Mô hình 0.8B đôi khi dịch sai câu phủ định hoặc so sánh. Bật chế độ **Song ngữ** để đối chiếu với bản gốc, và sửa thuật ngữ trong bảng 📖.
</details>

<details>
<summary><b>Dữ liệu của tôi được lưu ở đâu?</b></summary>

Trên máy bạn: `~/.cache/scholarflow` (Linux) hoặc `%USERPROFILE%\.cache\scholarflow` (Windows). App không gửi gì lên mạng, ngoài lần tải mô hình đầu tiên từ Hugging Face.
</details>

## Phát triển

Cần Python 3.11+, [uv](https://docs.astral.sh/uv/), Node 20+, và `llama-server` trong `PATH`.

```bash
git clone https://github.com/vminh16/scholarflow && cd scholarflow
make install && make build                  # phụ thuộc + build giao diện
uv run scholarflow open book.pdf            # mở sách trong trình duyệt
uv run scholarflow desktop --port 8799      # backend của app desktop: http://127.0.0.1:8799
make test                                   # pytest + typecheck + test giao diện
```

<details>
<summary><b>Build app desktop</b></summary>

Cần thêm Rust. Trên Linux cần các gói `libwebkit2gtk-4.1-dev libgtk-3-dev librsvg2-dev libayatana-appindicator3-dev libxdo-dev patchelf`.

```bash
uv sync --group packaging
uv run python desktop/scripts/prepare_resources.py   # llama.cpp đã ghim phiên bản + backend PyInstaller
cd desktop && npm ci && npx tauri build              # .deb (Linux) hoặc setup .exe (Windows)
```

Thử vỏ desktop với một backend đang chạy: `SCHOLARFLOW_DEV_URL=http://127.0.0.1:8799 npx tauri dev`.
CI build bộ cài cho cả hai nền tảng mỗi khi đẩy tag `v*` ([workflow](.github/workflows/desktop.yml)).
</details>

<details>
<summary><b>Cấu trúc mã nguồn</b></summary>

```
src/scholarflow/
  core/       logic thuần: models, tags, glossary, kiểm lỗi, pipeline dịch, scheduler
  adapters/   PDF parser, llama-server, LLM kiểu OpenAI, cache SQLite
  api/        FastAPI: REST + SSE cho trình đọc
  desktop/    cài đặt lần đầu, tải mô hình, chọn GPU, mở/đóng sách
  cli.py      `scholarflow open` và `scholarflow desktop`
web/          giao diện React + TypeScript (PDF.js, KaTeX)
desktop/      vỏ Tauri v2 (Rust) và script đóng gói
tests/        pytest
```
</details>

Đóng góp, báo lỗi và đề xuất: mở [issue](https://github.com/vminh16/scholarflow/issues). Khi báo lỗi hiển thị, vui lòng gửi kèm số trang và ảnh chụp.

## Giấy phép

Mã nguồn: [AGPL-3.0](LICENSE). Mô hình: Apache-2.0, theo mô hình gốc [Qwen3.5](https://huggingface.co/Qwen/Qwen3.5-0.8B).

Xây dựng trên [llama.cpp](https://github.com/ggml-org/llama.cpp), [PyMuPDF](https://github.com/pymupdf/PyMuPDF), [PDF.js](https://github.com/mozilla/pdf.js), [KaTeX](https://github.com/KaTeX/KaTeX) và [Tauri](https://github.com/tauri-apps/tauri).
