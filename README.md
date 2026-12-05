<div align="center">

<img src="docs/assets/logo.svg" width="112" alt="ScholarFlow logo" />

# ScholarFlow

**Read English technical books in Vietnamese, translated on your own computer as you read.**

[![Release](https://img.shields.io/github/v/release/vminh16/scholarflow?include_prereleases&label=release)](https://github.com/vminh16/scholarflow/releases)
[![Build](https://img.shields.io/github/actions/workflow/status/vminh16/scholarflow/desktop.yml?label=build)](https://github.com/vminh16/scholarflow/actions/workflows/desktop.yml)
[![Model](https://img.shields.io/badge/%F0%9F%A4%97%20model-ScholarFlow%200.8B-yellow)](https://huggingface.co/mixp123/scholarflow-qwen3.5-0.8b-sft-v2-gguf)
[![License](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE)

**English** · [Tiếng Việt](README.vi.md)

<img src="docs/assets/screenshot.png" width="900" alt="ScholarFlow: the original PDF on the left, the Vietnamese translation on the right" />

</div>

ScholarFlow opens a PDF and shows a Vietnamese translation next to the original. The page you are looking at is translated first, and the text appears within seconds. Formulas, figures and pseudo-code are kept intact. Everything runs offline on a small model fine-tuned for English → Vietnamese technical text. A CPU is enough; a GPU makes it faster.

## Features

- **Side by side**: the original PDF on the left, the Vietnamese text on the right, scrolling together.
- **Translates where you read**: visible paragraphs first, the next pages in the background. Jump anywhere and that page comes first.
- **Math stays math**: inline formulas render with KaTeX; display equations, figures, tables and algorithm boxes come straight from the original.
- **Consistent terminology**: a built-in math/ML glossary that you can edit. Changing a term re-translates only the paragraphs that use it.
- **Offline and private**: after the one-time model download, nothing leaves your computer.
- **Light on resources**: about 1 GB of RAM for the model. A dedicated GPU is about 6× faster.
- **Remembers your place**: translations, reading position, notes and highlights are saved.

## Install

**Ubuntu / Debian (x86_64)**

```bash
curl -fsSL https://raw.githubusercontent.com/vminh16/scholarflow/main/scripts/install.sh | sh
```

**Windows 10/11 (x64)**, in PowerShell (no admin rights needed):

```powershell
irm https://raw.githubusercontent.com/vminh16/scholarflow/main/scripts/install.ps1 | iex
```

Installers are also available on the [Releases](https://github.com/vminh16/scholarflow/releases) page.

On first launch, ScholarFlow asks whether it may look for a GPU, then downloads the translation model (535 MB, once; an interrupted download resumes). After that, pick a PDF and start reading.

## Requirements

|  | Minimum | Recommended |
|---|---|---|
| Free RAM | 2 GB | 4 GB |
| CPU | x86_64, 4 cores | 8 cores |
| GPU | not required | dedicated GPU with Vulkan, ≥ 1 GB VRAM |
| Disk | 1 GB | 2 GB |

Measured on a laptop with an i5-11400H and an RTX 2050: about **2.7 s per paragraph on the CPU** and **0.4 s on the GPU**.

## How it works

```
 PDF ──► parser (PyMuPDF) ──► paragraphs · formulas · figures · tables
                                   │
         where you scroll ──► scheduler: visible paragraphs first, next pages after
                                   │
                    translation: glossary ─► model ─► checks ─► retry if needed
                                   │          (llama.cpp on CPU or Vulkan)
                                   ▼
              reader (React, PDF.js, KaTeX), streamed over SSE
```

- **Model**: [ScholarFlow 0.8B](https://huggingface.co/mixp123/scholarflow-qwen3.5-0.8b-sft-v2-gguf), fine-tuned from Qwen3.5-0.8B, quantized to Q4_K_M.
- **Desktop app**: a [Tauri v2](https://v2.tauri.app/) shell on the system WebView, with the Python backend and llama.cpp bundled in the installer.
- Architecture details: [docs/02-architecture.md](docs/02-architecture.md).

## FAQ

<details>
<summary><b>Do I need CUDA, PyTorch or an NVIDIA card?</b></summary>

No. ScholarFlow runs llama.cpp through **Vulkan**, which ships with NVIDIA, AMD and Intel graphics drivers. There is nothing extra to install. Without a suitable GPU it runs on the CPU.
</details>

<details>
<summary><b>How is the GPU chosen?</b></summary>

Only with your permission, ScholarFlow lists the GPUs that Vulkan can see and picks a **dedicated** GPU with enough free memory for the model (about 1 GB). Integrated GPUs share system RAM, so they are skipped: they are not faster than the CPU for this model and would compete for memory.
</details>

<details>
<summary><b>Which PDFs work?</b></summary>

Any PDF with a text layer: textbooks, papers, technical documentation, in one or two columns. Scanned books (images only) are not supported yet.
</details>

<details>
<summary><b>How good is the translation?</b></summary>

Fluent, with consistent terminology thanks to the glossary. Being a 0.8B model, it sometimes gets negations and comparisons wrong. Use **Bilingual** mode to check against the original, and fix terms in the glossary (📖).
</details>

<details>
<summary><b>Where is my data stored?</b></summary>

Locally, in `~/.cache/scholarflow` (Linux) or `%USERPROFILE%\.cache\scholarflow` (Windows). Apart from the first model download from Hugging Face, nothing is sent over the network.
</details>

## Development

Requires Python 3.11+, [uv](https://docs.astral.sh/uv/), Node 20+ and `llama-server` on your `PATH`.

```bash
git clone https://github.com/vminh16/scholarflow && cd scholarflow
make install && make build                  # dependencies and the web UI
uv run scholarflow open book.pdf            # read a book in the browser
uv run scholarflow desktop --port 8799      # desktop backend at http://127.0.0.1:8799
make test                                   # pytest, typecheck and UI tests
```

<details>
<summary><b>Building the desktop app</b></summary>

Requires Rust. On Linux, also install:

```bash
sudo apt-get install -y libwebkit2gtk-4.1-dev libgtk-3-dev librsvg2-dev libayatana-appindicator3-dev libxdo-dev patchelf
```

Then:

```bash
uv sync --group packaging
uv run python desktop/scripts/prepare_resources.py   # pinned llama.cpp + PyInstaller backend
cd desktop && npm ci && npx tauri build              # .deb on Linux, setup .exe on Windows
```

To try the shell against a running backend:

```bash
SCHOLARFLOW_DEV_URL=http://127.0.0.1:8799 npx tauri dev
```

CI builds installers for both platforms on every `v*` tag ([workflow](.github/workflows/desktop.yml)).
</details>

<details>
<summary><b>Project layout</b></summary>

```
src/scholarflow/
  core/       pure logic: models, tags, glossary, checks, translation pipeline, scheduler
  adapters/   PDF parser, llama-server, OpenAI-compatible LLM client, SQLite cache
  api/        FastAPI: REST and SSE for the reader
  desktop/    first-run setup, model download, GPU choice, opening and closing books
  cli.py      `scholarflow open` and `scholarflow desktop`
web/          React + TypeScript UI (PDF.js, KaTeX)
desktop/      Tauri v2 shell (Rust) and packaging scripts
tests/        pytest
```
</details>

Bug reports and ideas are welcome in [issues](https://github.com/vminh16/scholarflow/issues). For display problems, please include the page number and a screenshot.

## License

Code: [AGPL-3.0](LICENSE). Model: Apache-2.0, following the base model [Qwen3.5](https://huggingface.co/Qwen/Qwen3.5-0.8B).

Built on [llama.cpp](https://github.com/ggml-org/llama.cpp), [PyMuPDF](https://github.com/pymupdf/PyMuPDF), [PDF.js](https://github.com/mozilla/pdf.js), [KaTeX](https://github.com/KaTeX/KaTeX) and [Tauri](https://github.com/tauri-apps/tauri).
