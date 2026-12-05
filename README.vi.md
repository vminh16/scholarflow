<div align="center">

<img src="docs/assets/logo.svg" width="112" alt="Logo ScholarFlow" />

# ScholarFlow

**Đọc sách kỹ thuật tiếng Anh bằng tiếng Việt, dịch ngay trên máy bạn trong lúc đọc.**

[![Release](https://img.shields.io/github/v/release/vminh16/scholarflow?include_prereleases&label=release)](https://github.com/vminh16/scholarflow/releases)
[![Build](https://img.shields.io/github/actions/workflow/status/vminh16/scholarflow/desktop.yml?label=build)](https://github.com/vminh16/scholarflow/actions/workflows/desktop.yml)
[![Model](https://img.shields.io/badge/%F0%9F%A4%97%20model-ScholarFlow%200.8B-yellow)](https://huggingface.co/mixp123/scholarflow-qwen3.5-0.8b-sft-v2-gguf)
[![License](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE)

[English](README.md) · **Tiếng Việt**

<img src="docs/assets/screenshot.png" width="900" alt="ScholarFlow: PDF gốc bên trái, bản dịch tiếng Việt bên phải" />

</div>

ScholarFlow mở file PDF và hiện bản dịch tiếng Việt ngay cạnh bản gốc. Trang bạn đang xem được dịch trước, chỉ vài giây là có chữ. Công thức, hình và pseudo-code giữ nguyên như bản gốc. App chạy hoàn toàn offline với một mô hình nhỏ được fine-tune riêng cho văn bản kỹ thuật Anh → Việt. Máy chỉ cần CPU là đủ, có GPU thì nhanh hơn.

## Tính năng

- **Đọc song song**: PDF gốc bên trái, bản tiếng Việt bên phải, hai bên cuộn theo nhau.
- **Dịch đúng chỗ bạn đọc**: đoạn đang hiện trên màn hình được dịch trước, các trang tiếp theo được dịch sẵn. Nhảy sang trang nào thì trang đó được ưu tiên.
- **Giữ nguyên công thức**: công thức trong dòng hiển thị bằng KaTeX; công thức riêng dòng, hình, bảng và khung thuật toán lấy trực tiếp từ bản gốc.
- **Thuật ngữ nhất quán**: có sẵn bộ thuật ngữ Toán/ML và bạn có thể chỉnh sửa. Đổi một thuật ngữ thì chỉ những đoạn có thuật ngữ đó được dịch lại.
- **Offline và riêng tư**: sau lần tải mô hình đầu tiên, không dữ liệu nào rời khỏi máy bạn.
- **Nhẹ**: mô hình chỉ dùng khoảng 1 GB RAM. Với card đồ họa rời, tốc độ nhanh hơn khoảng 6 lần.
- **Nhớ chỗ đang đọc**: bản dịch, vị trí đọc, ghi chú và highlight đều được lưu lại.

## Cài đặt

**Ubuntu / Debian (x86_64)**

```bash
curl -fsSL https://raw.githubusercontent.com/vminh16/scholarflow/main/scripts/install.sh | sh
```

**Windows 10/11 (x64)**, chạy trong PowerShell (không cần quyền admin):

```powershell
irm https://raw.githubusercontent.com/vminh16/scholarflow/main/scripts/install.ps1 | iex
```

Bạn cũng có thể tải bộ cài ở trang [Releases](https://github.com/vminh16/scholarflow/releases).

Ở lần mở đầu tiên, ScholarFlow hỏi bạn có cho phép kiểm tra GPU không, rồi tải mô hình dịch (535 MB, chỉ tải một lần; nếu bị ngắt giữa chừng, lần sau sẽ tải tiếp). Sau đó bạn chọn file PDF và bắt đầu đọc.

## Cấu hình máy

|  | Tối thiểu | Khuyến nghị |
|---|---|---|
| RAM trống | 2 GB | 4 GB |
| CPU | x86_64, 4 nhân | 8 nhân |
| GPU | không bắt buộc | card rời hỗ trợ Vulkan, VRAM từ 1 GB |
| Ổ đĩa | 1 GB | 2 GB |

Đo trên laptop i5-11400H, RTX 2050: mỗi đoạn văn mất khoảng **2,7 giây trên CPU** và **0,4 giây trên GPU**.

## Cách hoạt động

```
 PDF ──► trình phân tích (PyMuPDF) ──► đoạn văn · công thức · hình · bảng
                                   │
          bạn cuộn tới đâu ──► bộ điều phối: đoạn đang xem trước, trang sau tiếp theo
                                   │
                    dịch: thuật ngữ ─► mô hình ─► kiểm tra ─► dịch lại nếu cần
                                   │          (llama.cpp trên CPU hoặc Vulkan)
                                   ▼
              trình đọc (React, PDF.js, KaTeX), chữ hiện dần qua SSE
```

- **Mô hình**: [ScholarFlow 0.8B](https://huggingface.co/mixp123/scholarflow-qwen3.5-0.8b-sft-v2-gguf), fine-tune từ Qwen3.5-0.8B, lượng tử hóa Q4_K_M.
- **App desktop**: vỏ [Tauri v2](https://v2.tauri.app/) dùng WebView có sẵn của hệ điều hành; backend Python và llama.cpp nằm sẵn trong bộ cài.
- Chi tiết kiến trúc: [docs/02-architecture.md](docs/02-architecture.md).

## Câu hỏi thường gặp

<details>
<summary><b>Có cần CUDA, PyTorch hay card NVIDIA không?</b></summary>

Không. ScholarFlow chạy llama.cpp qua **Vulkan**, vốn có sẵn trong driver đồ họa của NVIDIA, AMD và Intel, nên bạn không phải cài thêm gì. Nếu máy không có GPU phù hợp, app sẽ chạy trên CPU.
</details>

<details>
<summary><b>App chọn GPU như thế nào?</b></summary>

Khi được bạn cho phép, ScholarFlow liệt kê các GPU mà Vulkan nhận ra và chọn một **card rời** còn đủ bộ nhớ trống cho mô hình (khoảng 1 GB). GPU tích hợp dùng chung RAM với máy nên sẽ bị bỏ qua: với mô hình này, chúng không nhanh hơn CPU mà còn chiếm thêm RAM.
</details>

<details>
<summary><b>App đọc được loại PDF nào?</b></summary>

Mọi PDF có lớp chữ: giáo trình, bài báo khoa học, tài liệu kỹ thuật, dàn trang một hoặc hai cột. Sách scan (chỉ có ảnh) hiện chưa được hỗ trợ.
</details>

<details>
<summary><b>Chất lượng bản dịch thế nào?</b></summary>

Câu văn trôi chảy, thuật ngữ nhất quán nhờ bộ thuật ngữ. Vì là mô hình 0.8B, đôi khi nó dịch sai câu phủ định hoặc câu so sánh. Hãy bật chế độ **Song ngữ** để đối chiếu với bản gốc, và sửa thuật ngữ trong bảng thuật ngữ (📖).
</details>

<details>
<summary><b>Dữ liệu của tôi được lưu ở đâu?</b></summary>

Trên máy bạn, trong `~/.cache/scholarflow` (Linux) hoặc `%USERPROFILE%\.cache\scholarflow` (Windows). Ngoài lần tải mô hình đầu tiên từ Hugging Face, app không gửi gì lên mạng.
</details>

## Phát triển

Cần Python 3.11 trở lên, [uv](https://docs.astral.sh/uv/), Node 20 trở lên và `llama-server` trong `PATH`.

```bash
git clone https://github.com/vminh16/scholarflow && cd scholarflow
make install && make build                  # cài thư viện và build giao diện
uv run scholarflow open book.pdf            # đọc sách trong trình duyệt
uv run scholarflow desktop --port 8799      # backend của app desktop tại http://127.0.0.1:8799
make test                                   # pytest, typecheck và test giao diện
```

<details>
<summary><b>Build app desktop</b></summary>

Cần cài Rust. Trên Linux, cài thêm:

```bash
sudo apt-get install -y libwebkit2gtk-4.1-dev libgtk-3-dev librsvg2-dev libayatana-appindicator3-dev libxdo-dev patchelf
```

Sau đó:

```bash
uv sync --group packaging
uv run python desktop/scripts/prepare_resources.py   # llama.cpp (đã ghim phiên bản) và backend PyInstaller
cd desktop && npm ci && npx tauri build              # ra file .deb trên Linux, setup .exe trên Windows
```

Chạy thử vỏ desktop với một backend đang chạy sẵn:

```bash
SCHOLARFLOW_DEV_URL=http://127.0.0.1:8799 npx tauri dev
```

CI tự build bộ cài cho cả hai nền tảng mỗi khi có tag `v*` ([workflow](.github/workflows/desktop.yml)).
</details>

<details>
<summary><b>Cấu trúc mã nguồn</b></summary>

```
src/scholarflow/
  core/       logic thuần: mô hình dữ liệu, thẻ, thuật ngữ, kiểm tra, pipeline dịch, bộ điều phối
  adapters/   phân tích PDF, llama-server, client LLM chuẩn OpenAI, cache SQLite
  api/        FastAPI: REST và SSE cho trình đọc
  desktop/    cài đặt lần đầu, tải mô hình, chọn GPU, mở và đóng sách
  cli.py      `scholarflow open` và `scholarflow desktop`
web/          giao diện React + TypeScript (PDF.js, KaTeX)
desktop/      vỏ Tauri v2 (Rust) và script đóng gói
tests/        pytest
```
</details>

Mọi báo lỗi và góp ý xin gửi qua [issues](https://github.com/vminh16/scholarflow/issues). Với lỗi hiển thị, vui lòng kèm số trang và ảnh chụp màn hình.

## Giấy phép

Mã nguồn: [AGPL-3.0](LICENSE). Mô hình: Apache-2.0, theo giấy phép của mô hình gốc [Qwen3.5](https://huggingface.co/Qwen/Qwen3.5-0.8B).

Xây dựng trên [llama.cpp](https://github.com/ggml-org/llama.cpp), [PyMuPDF](https://github.com/pymupdf/PyMuPDF), [PDF.js](https://github.com/mozilla/pdf.js), [KaTeX](https://github.com/KaTeX/KaTeX) và [Tauri](https://github.com/tauri-apps/tauri).
