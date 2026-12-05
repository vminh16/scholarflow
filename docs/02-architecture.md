# ScholarFlow: Kiến trúc ứng dụng v0.1

*Cập nhật 2026-11-18 · Bộ tài liệu: [01 Sản phẩm](01-product.md) · **02 Kiến trúc** · [03 Nghiên cứu & đánh giá](03-research-and-evaluation.md) · [04 Giải pháp](04-solution.md)*

> Tài liệu này mô tả **cách xây**: cấu trúc repo, các lớp, design pattern, hợp đồng dữ liệu và API. Nó thay kiến trúc gốc (Chrome extension + web, FastAPI gateway, Redis/Postgres+pgvector, GPU server chạy 2 engine). Các nguyên lý còn giữ từ bản gốc được liệt kê ở §1.

## 1. Mục tiêu kiến trúc

| Mục tiêu | Hệ quả thiết kế |
|---|---|
| Chạy local, CPU-only, không tài khoản | Một tiến trình Python vừa chạy API vừa serve UI. Model chạy ở tiến trình riêng (llama.cpp `llama-server`), gọi qua HTTP |
| Độ trễ cảm nhận tối thiểu (TTFP < 2s) | Scheduler ưu tiên theo vị trí đọc; streaming từng token qua SSE; cache bền vững |
| Đổi model hoặc backend không phải sửa lõi | Kiến trúc hexagonal: lõi chỉ biết interface `Translator` |
| Đúng công thức, code, thuật ngữ (P1, P3, P4) | Thẻ bảo vệ `<mK/> <cK/> <rK/>`; glossary; kiểm lỗi rồi dịch lại kèm phản hồi |
| Dễ đóng góp và kiểm thử | Lõi thuần Python, không phụ thuộc I/O; có adapter giả (`FakeTranslator`, `MemoryCache`) cho test |

**Giữ từ kiến trúc gốc:**
- Xử lý theo khung nhìn (viewport-driven).
- Định danh nội dung bằng hash, để không bao giờ dịch lại một đoạn đã dịch.
- Đồng bộ 2 panel theo từng block (§7).
- Tách luồng phân tích bố cục khỏi luồng dịch.

**Bỏ:**
- Hai engine trên GPU (Seq2Seq NMT + SLM) và lập luận "Seq2Seq 0% bỏ sót". Lập luận này sai, xem [03 §2](03-research-and-evaluation.md#2-cơ-sở-nghiên-cứu-đã-kiểm-chứng).
- Gateway, Redis, Postgres/pgvector, Celery.

## 2. Cấu trúc thư mục

```
scholarflow/
├── pyproject.toml            # package Python (uv, hatchling), entry point `scholarflow`, ruff, pytest
├── Makefile                  # install / build / test / lint / dev-api / dev-web
├── .env.example              # cấu hình endpoint LLM, thư mục dữ liệu
├── src/scholarflow/
│   ├── core/                 # LÕI: thuần logic, không I/O ngoài interface
│   │   ├── models.py         #   Book, Block, Span, Translation, BlockKind, Status
│   │   ├── annotations.py    #   Annotation, ReaderState + kiểm tra dữ liệu từ trình duyệt
│   │   ├── ports.py          #   interface: Translator, TranslationCache, BookParser, AnnotationStore
│   │   ├── tags.py           #   thẻ bảo vệ <m1/> <c1/> <r1/>: TagWriter, tag_problems
│   │   ├── glossary.py       #   Term, Policy, Glossary (seed + user, Aho-Corasick)
│   │   ├── qa.py             #   kiểm lỗi một bản dịch: thẻ, thuật ngữ, tỷ lệ độ dài
│   │   ├── pipeline.py       #   TranslationService: prompt → stream → QA → retry → cache
│   │   ├── scheduler.py      #   ReadingScheduler: hàng đợi ưu tiên theo vị trí đọc
│   │   └── events.py         #   EventBus: pub/sub sự kiện dịch → SSE
│   ├── adapters/             # ADAPTER: hiện thực các port bằng thư viện cụ thể
│   │   ├── pdf_parser.py     #   PyMuPDF → Book IR (BookParser)
│   │   ├── llm_openai.py     #   mọi endpoint kiểu OpenAI: llama.cpp, Ollama, OpenAI… (Translator)
│   │   ├── llm_fake.py       #   translator giả cho demo và test (Translator)
│   │   ├── sqlite_cache.py   #   cache SQLite + MemoryCache cho test (TranslationCache)
│   │   ├── sqlite_annotations.py  # chú thích + vị trí đọc, MemoryAnnotationStore cho test (AnnotationStore)
│   │   └── pdf_export.py     #   PyMuPDF: ghi chú thích vào bản sao PDF
│   ├── bench/                # công cụ benchmark: trích D2L, lấy mẫu, lô chatbot, trang duyệt
│   ├── api/app.py            # ADAPTER HTTP: FastAPI, REST + SSE, serve UI tĩnh
│   ├── cli.py                # COMPOSITION ROOT: đọc cấu hình, lắp các thành phần, chạy server
│   ├── config.py             # Settings từ biến môi trường
│   ├── data/glossary_seed.json  # glossary hạt giống Toán/ML (Anh→Việt)
│   └── static/               # UI đã build (gitignored, do `make build` tạo)
├── web/                      # Reader UI: Vite + React + TypeScript
│   └── src/
│       ├── api/types.ts      #   kiểu dữ liệu khớp backend (§5)
│       ├── api/client.ts     #   fetch + EventSource
│       ├── hooks/            #   useTranslations (reducer sự kiện), useReadingFocus (báo vị trí đọc), useAnnotations
│       └── components/
│           ├── pdf/          #   PdfViewer: nơi DUY NHẤT import pdf.js; PdfPane, Toolbar, Sidebar, AnnotationLayer, coords.ts (+ test)
│           └── …             #   ReaderPane (KaTeX), GlossaryPanel
├── tests/                    # pytest cho lõi
├── docs/                     # 01 sản phẩm, 02 kiến trúc, 03 nghiên cứu & đánh giá, research/ audit
└── experiments/tool-eval/    # thí nghiệm tool có sẵn (FINDINGS.md); work/ gitignored
```

## 3. Các lớp và design pattern

```mermaid
flowchart LR
  subgraph Adapters_in [Adapter vào]
    CLI[cli.py<br/>composition root]
    API[api/app.py<br/>REST + SSE]
  end
  subgraph Core [core/ — thuần logic]
    SCH[ReadingScheduler] --> SVC[TranslationService]
    SVC --> QA[qa.check]
    SVC --> GL[Glossary]
    SCH --> BUS[EventBus]
  end
  subgraph Adapters_out [Adapter ra]
    PDF[PdfParser]
    LLM[OpenAICompatTranslator / FakeTranslator]
    DB[SqliteCache]
  end
  CLI --> SCH
  API --> SCH
  API --> BUS
  SVC -. Translator port .-> LLM
  SVC -. TranslationCache port .-> DB
  CLI -. BookParser port .-> PDF
```

| Pattern | Ở đâu | Vì sao dùng (không dùng cho có) |
|---|---|---|
| **Hexagonal / Ports & Adapters** | `core/ports.py` ↔ `adapters/` | Model mặc định Qwen3-4B (benchmark v0.0), nhưng vẫn đổi llama.cpp ↔ Ollama ↔ API cloud mà lõi không đổi; test lõi không cần mạng |
| **Strategy** | Các `Translator` (openai-compat, fake) | Chọn backend lúc chạy bằng `--backend` |
| **Repository** | `TranslationCache` / `SqliteCache` | Cache bền vững qua các lần mở sách; test dùng `MemoryCache` |
| **Pipeline + retry kèm phản hồi** | `TranslationService.translate` | Kiểm lỗi (thiếu thẻ, sai thuật ngữ, tỷ lệ độ dài) được đưa lại vào prompt cho lần dịch sau. Đây là cách giải trực tiếp P1, P3, P4 |
| **Priority scheduler (producer/consumer)** | `ReadingScheduler` | Dịch các block đang thấy theo thứ tự đọc, rồi dịch trước ít nhất một trang sau block cuối (khi bật prefetch), sau đó lấp phần còn lại của cửa sổ đọc và dịch trước chương nếu đã bật (P6) |
| **Observer / pub-sub** | `EventBus` → SSE | Nhiều tab reader nhận cùng luồng sự kiện; scheduler không biết gì về HTTP |
| **Placeholder masking** | `core/tags.py` | Công thức, code và tham chiếu không bao giờ đi qua model dưới dạng chữ thường |
| **Adapter / Facade (frontend)** | `web/src/components/pdf/PdfViewer` | Chỉ một chỗ được import pdf.js; app dùng interface nhỏ `scrollTo`, `pageRect`, `onPageChange`, `selection`. pdf.js đổi API giữa các bản lớn thì chỉ sửa một file |
| **Repository (chú thích)** | `AnnotationStore` / `SqliteAnnotationStore` | Chú thích và vị trí đọc sống ngoài file PDF, nên file gốc, hash và cache không đổi |
| **Composition root** | `cli.py` | Mọi phụ thuộc được lắp ở một chỗ, không cần container DI |

**Ranh giới backend / frontend** (v0.1-reader, chi tiết ở 04 R1–R5):
- **Frontend thuần**, không gọi backend: hiển thị PDF, lớp chữ, bôi đen/copy, tìm kiếm, zoom, link, lịch sử điều hướng, mục lục ở thanh bên, vẽ và sửa highlight/ghi chú. Đều đọc từ `GET /api/book/pdf`.
- **Backend** chỉ làm hai việc: **lưu trữ bền vững** (chú thích, vị trí đọc) và **ghi file PDF** (xuất bản sao có chú thích bằng PyMuPDF).
- Lõi Python không biết gì về pdf.js; frontend không biết gì về định dạng chú thích trong file PDF. Hai bên chỉ chung hợp đồng `Annotation` (§5.1b).
- **Không bao giờ ghi vào file PDF gốc.**

**Cố ý không dùng:** DI container, ORM, message broker, microservice, global state. Ứng dụng chỉ có một tiến trình và một cuốn sách mỗi lần chạy.

## 4. Luồng chạy

```mermaid
sequenceDiagram
  actor U as Người đọc
  participant CLI as cli.py
  participant UI as Reader (web)
  participant API as api/app.py
  participant S as ReadingScheduler
  participant T as TranslationService
  participant L as llama-server (CPU)

  U->>CLI: scholarflow open book.pdf
  CLI->>CLI: Settings → PdfParser.parse → Glossary → SqliteCache → Translator
  CLI->>S: start(workers) ; requeue(all) — đoạn đã cache có ngay
  CLI->>UI: mở trình duyệt localhost
  UI->>API: GET /api/book, /api/translations ; mở EventSource /api/events
  UI->>API: POST /api/focus {index, last} (block đầu và cuối đang thấy)
  API->>S: set_focus(index, last=last)
  S->>T: translate(đoạn chờ đầu tiên đang thấy)
  T->>L: stream(system, user prompt có glossary + đoạn trước)
  L-->>T: token…
  T-->>UI: SSE delta (qua EventBus)
  T->>T: qa.check → lỗi? reset + dịch lại kèm phản hồi
  T-->>UI: SSE done {text, status, issues}
  U->>UI: cuộn trang → POST /api/focus (debounce 600 ms) → cập nhật cửa sổ đọc
```

## 5. Hợp đồng dữ liệu

### 5.1 Book IR (`core/models.py`, `web/src/api/types.ts`)

```json
{
  "id": "sha256 của file",
  "title": "Deep Learning",
  "page_count": 800,
  "blocks": [
    {
      "id": "p218b7", "index": 1532, "page": 218, "kind": "text",
      "bbox": [0.12, 0.40, 0.88, 0.51],
      "text": "The predictions … are then given by <m1/>. We assume … a <c1/> operation …",
      "spans": {"<m1/>": {"kind": "m", "value": "\\boldsymbol{HW}^{(2)}",
                        "source": {"page": 218, "bbox": [0.53, 0.42, 0.59, 0.44], "uncertain": false}},
                "<c1/>": {"kind": "c", "value": "cross_entropy"}}
    },
    {"id": "p218b9", "index": 1534, "page": 218, "kind": "display_math", "bbox": [0.28, 0.53, 0.86, 0.57], "text": "", "spans": {}}
  ]
}
```

### 5.1b Chú thích và vị trí đọc (`core/annotations.py`)

```json
{
  "id": "uuid do client sinh", "book_id": "sha256 của file", "page": 218,
  "kind": "highlight",
  "rects": [[0.12, 0.40, 0.88, 0.42], [0.12, 0.42, 0.55, 0.44]],
  "color": "yellow", "quote": "back-propagation algorithm", "note": "xem lại 6.5.2",
  "block_id": "p218b7", "created": "2026-11-18T10:00:00Z", "updated": "2026-11-18T10:00:00Z"
}
```

- `kind`: `highlight` (có `rects`) hoặc `note` (một điểm ghim, `rects` chứa đúng một hình chữ nhật nhỏ). Highlight có `note` khác rỗng là highlight kèm ghi chú.
- Tọa độ chuẩn hóa `[0, 1]` theo trang, **cùng quy ước với `bbox` của Block**. Không phụ thuộc mức zoom.
- `quote` và `block_id` để sau này hiện chú thích bên panel tiếng Việt.
- `ReaderState = {"book_id", "page", "scale"}`; `scale` là số hoặc `"page-width"` / `"page-fit"`.

- `section`: đường dẫn mục lục của block (ví dụ `"6 Deep Feedforward Networks > 6.5 Back-Propagation"`), gán từ outline của PDF, hoặc heading gần nhất khi không có outline. Câu ngữ cảnh của đoạn trước chỉ dùng khi cùng `section`.
- `kind`: `text`, `heading` (dịch) · `display_math`, `figure` (hiển thị ảnh cắt từ trang gốc, không dịch) · `code` (giữ nguyên).
- Client thay thẻ bằng KaTeX (`m`), `<code>` (`c`) hoặc chữ gốc (`r`). Toán trong dòng có `source.page` (từ 0, có thể khác trang đầu đoạn) và `source.bbox` chuẩn hóa theo trang hiển thị. Nếu parser gắn `source.uncertain` hoặc KaTeX báo lỗi, client tải ảnh cắt từ PDF gốc.

### 5.2 HTTP API

| Method | Path | Mô tả |
|---|---|---|
| GET | `/api/book` | Book IR |
| GET | `/api/book/pdf` | File PDF gốc (panel trái, PDF.js) |
| GET | `/api/blocks/{id}/image` | PNG cắt vùng `display_math` / `figure` (PyMuPDF `get_pixmap(clip=…)`) |
| GET | `/api/blocks/{id}/math/{number}/image` | PNG cắt vùng nguồn của thẻ toán `<m{number}/>` thuộc block, dùng LRU cache |
| GET | `/api/translations` | Ảnh chụp các bản dịch đã xong (khi tải lại trang) |
| POST | `/api/focus` | `{"index": int, "last": int}` xác định hai đầu của phạm vi đang thấy. `{"index": null}` báo khung nhìn trống, `{"index": int}` báo một block, `{"index": int, "pin": true}` ưu tiên một block khi rê chuột |
| GET | `/api/events` | SSE (§5.3) |
| GET | `/api/glossary` | `{"seed": [Term], "user": [Term]}` |
| PUT | `/api/glossary` | `[Term]`: thay glossary người dùng, kiểm tra hợp lệ (`parse_terms`), đưa lại vào hàng đợi các đoạn có chứa thuật ngữ bị đổi |
| GET | `/api/annotations` | `[Annotation]` của sách đang mở |
| PUT | `/api/annotations/{id}` | thêm hoặc sửa một chú thích; kiểm tra hợp lệ, sai trả 422 |
| DELETE | `/api/annotations/{id}` | xóa một chú thích |
| GET / PUT | `/api/state` | `ReaderState`: trang và mức zoom lần trước |
| POST | `/api/export` | trả về bản sao PDF có chú thích; file gốc không đổi |
| GET | `/` | UI đã build |

`Term = {"source": str, "target": str, "policy": "TRANSLATE" | "PARENTHETICAL" | "KEEP_EN"}`

### 5.3 Sự kiện SSE

| `type` | Dữ liệu | UI làm gì |
|---|---|---|
| `status` | `id, status: "running" \| "pending"` | `running`: hiện đang dịch. `pending`: đoạn bị đưa lại hàng đợi (sửa glossary), bỏ bản cũ và các `delta` còn tới của lượt chạy cũ |
| `delta` | `id, d` (một mẩu token) | Nối vào đoạn, bỏ thẻ chưa đóng ở cuối |
| `reset` | `id` | Xóa bản đang stream (kiểm lỗi thất bại, model dịch lại) |
| `done` | `id, text, status: done\|flagged\|error, issues[]` | Hiện bản cuối và danh sách lỗi QA. Thiếu hoặc thừa thẻ toán ở trạng thái `flagged` thì hiện đoạn văn gốc kèm ghi chú. |

### 5.4 Khóa cache

`sha256(PROMPT_VERSION, translator.name, block.text, previous_block.text, fingerprint(thuật ngữ khớp trong đoạn))`

Hệ quả:
- Sửa glossary chỉ làm mất hiệu lực các đoạn có chứa thuật ngữ đó.
- Đổi model hoặc prompt thì dịch lại.
- Đoạn `flagged` không được cache, nên lần sau sẽ được thử lại.

## 6. Ghi chú cho parser PDF (quan sát thực tế)

Quan sát trên sách Goodfellow (in từ Chrome, font Computer Modern) với PyMuPDF 1.28. Kế hoạch chi tiết nằm trong docstring của `adapters/pdf_parser.py`.

| Quan sát | Hệ quả |
|---|---|
| Thân bài dùng `ComputerModernRoman` 12.9pt; toán dùng `CMMI*`, `CMMIB*`, `CMSY*`, `CMEX*`, `MSBM*`; chỉ số dùng `CMR6–8` cỡ khoảng 9.4pt, lệch baseline khoảng 4pt | Phân loại theo font + cỡ chữ + baseline → `^{}` / `_{}` |
| Code dùng `ComputerModernTypewriter`, `CMTT10`, `CMUTypewriter*` | Gắn thẻ `<cK/>` |
| PyMuPDF tách một đoạn văn thành nhiều block 1–7 dòng | Gộp block; đoạn mới chỉ khi dòng đầu thụt lề hoặc khoảng cách dọc > 1 dòng |
| Một phương trình display bị vỡ thành nhiều block nhỏ cùng dải dọc (W⁽¹⁾, +, "J = MLE + λ", "i,j", "(6.56)") | Gộp theo dải dọc thành một block `display_math` rồi cắt ảnh từ trang gốc |
| Hình là ảnh raster (block type 1), không phải vector; header có một ảnh mỏng 1px làm đường kẻ | Block `figure` = ảnh; bỏ ảnh mỏng < 5pt |
| Header "CHAPTER 6…" ở đầu trang; số trang là block chỉ có chữ số | Loại bỏ |
| Có ligature "ﬁ" | Tắt cờ `TEXT_PRESERVE_LIGATURES` |

**Hiện thực (v0.1)** làm ở mức **ký tự**, không dựa vào cách PyMuPDF chia block: bản in từ Chrome cắt một dòng thành nhiều mảnh lộn thứ tự, vẽ `_` của code thành glyph riêng, và đặt tử/mẫu của phân số trong dòng ở baseline riêng.

| Bước | Cách làm |
|---|---|
| Dòng | Ký tự cỡ thân bài gom theo baseline; ký tự nhỏ (chỉ số) và glyph CMEX gắn vào dòng gần nhất; khoảng trắng không được tạo dòng |
| Phân loại ký tự | Toán: font (`CMMI`, `CMSY`, `CMEX`, `MSBM`, `SansSerif`…, cộng `CMR`/`CMBX` khi thân bài không phải CMR), chữ Hy Lạp, Unicode `Sm`, chỉ số. Code: font typewriter. Ký tự trung tính (số, dấu, khoảng trắng) nằm giữa hai ký tự toán thì thuộc cụm toán |
| LaTeX | Lệch baseline → `^{}`/`_{}` (đệ quy); cặp chỉ số trên + dưới không có ký tự gốc (hoặc đứng sau toán tử) → `\frac`; `CMMIB` → `\boldsymbol`, `CMBX` → `\mathbf`, chữ hoa `CMSY` → `\mathcal`; dấu mũ → `\hat`; glyph PUA của CMEX/CMSY ánh xạ theo bảng mã TeX (∑, ⊤, ′) |
| Đoạn | Thụt lề, khoảng cách dọc, dòng cuối ngắn, gạch đầu dòng; nối gạch nối dựa trên từ điển các từ có gạch nối xuất hiện giữa dòng ("symbol-to-number" giữ, "algo-rithm" bỏ); đoạn bị ngắt trang được nối lại |
| Hình | Vùng giữa dòng văn bản cuối phía trên và caption "Figure N:" (nhãn trục bị bỏ), thu gọn theo hàng có mực |

Đo trên chương 6 Goodfellow (60 trang, 1,4 s): 436 block, 750 cụm toán trong dòng, **0 lỗi KaTeX**; mọi heading mục 6.x được nhận đúng (kiểm tay).

Ngoài scope v0.1: PDF 2 cột, sách scan, thứ tự đọc theo Tagged PDF, cụm toán 2D phức tạp trong dòng (căn, ma trận) chỉ được xấp xỉ.

## 7. Frontend

- **State:** một `useReducer` cho `Record<blockId, Translation>`, cập nhật từ sự kiện SSE và khởi tạo từ `/api/translations`. Không dùng thư viện state.
- **Panel PDF:** `PdfViewer` bọc `PDFViewer` của pdf.js. Panel dịch → PDF: `scrollTo` (không phát sự kiện). PDF → panel dịch: qua `onNavigate`, khi người đọc cuộn panel PDF hoặc nhảy (mục lục, link, số trang, tìm, Alt+←/→). Zoom không tính là nhảy. **Panel dẫn:** panel người đọc chạm gần nhất (lăn chuột, chạm, phím, thanh cuộn) dẫn, panel kia đi theo và không đẩy ngược lại, nên hai panel không kéo nhau qua lại.
- **Vị trí đọc.** Panel dẫn báo block đầu và cuối đang thấy qua `POST /api/focus`, với debounce 600 ms khi cuộn và gửi ngay khi nhảy có chủ đích (mục lục, số trang, link, tìm, Alt+←/→). Phạm vi mới thay thế phạm vi cũ. Scheduler có thể hủy đoạn đang dịch ngoài cửa sổ mới khi còn đoạn chờ trong cửa sổ.
- **Đồng bộ 2 panel** (giữ từ kiến trúc gốc): nội suy tuyến tính theo từng block. Tiếng Việt dài hơn tiếng Anh 25–30%, nhưng hai panel vẫn khớp theo đoạn:
  $$Y_{\text{left}} = y_{\min}(b) + \frac{Y_{\text{right}} - Y_{\text{right}}(b)}{H_{\text{right}}(b)}\,\big(y_{\max}(b) - y_{\min}(b)\big)$$
  Trong đó $b$ là block chứa điểm neo, $(y_{\min}, y_{\max})$ là bbox của $b$ trên trang PDF (pixel), và $H_{\text{right}}(b)$ là chiều cao thực tế của $b$ ở panel phải. Rê chuột hoặc bấm một block thì bbox đó sáng lên ở panel trái.
- **Hiển thị an toàn.** Text từ model render dưới dạng text node. HTML chèn vào chỉ đến từ KaTeX (`throwOnError: true`).
- **Build:** `vite build` ra `src/scholarflow/static`, để `pip install` / `uvx scholarflow` có sẵn UI.

## 8. Cấu hình

Biến môi trường (`.env.example`), CLI flag ghi đè:

| Biến | Mặc định | Ghi chú |
|---|---|---|
| `SCHOLARFLOW_LLM_BASE_URL` | `http://127.0.0.1:8080/v1` | `llama-server` chạy CPU |
| `SCHOLARFLOW_LLM_MODEL` | `local` | |
| `SCHOLARFLOW_LLM_API_KEY` | rỗng | Chỉ cần cho endpoint cloud |
| `SCHOLARFLOW_DATA_DIR` | `~/.cache/scholarflow` | `cache.sqlite`, `glossary.user.json` |

Trong code (`Settings`): `workers=1` (CPU), `prefetch_pages=2`, `max_retries=2`.

## 9. Kiểm thử

| Mức | Nội dung |
|---|---|
| Unit (pytest) | `tags`, `glossary` (số nhiều), `pipeline` (kiểm lỗi → dịch lại → flagged, cache), `scheduler` (thứ tự ưu tiên, race khi sửa glossary lúc đang dịch, thử lại khi lỗi) |
| Parser | PDF tự sinh bằng PyMuPDF trong `tests/test_pdf_parser.py` (không commit sách có bản quyền); chương 6 Goodfellow kiểm bằng KaTeX + xem tay |
| API | `tests/test_api.py`: FastAPI TestClient, hợp đồng §5 với translator giả |
| End-to-end | `make dev-api BOOK=…` (fake backend) + mở trình duyệt; sau đó chạy với `llama-server` thật |
| Hiệu năng | Đo TTFP và token/giây trên CPU (tiêu chí ở [01 §7](01-product.md#7-tiêu-chí-hoàn-thành-v01)) |

## 10. Trạng thái từng module

| Module | Trạng thái |
|---|---|
| `core/` | Xong v0.1, có test |
| `adapters/pdf_parser.py` | Xong v0.1 cho PDF số một cột; có test trên PDF tự sinh |
| `adapters/llm_openai.py`, `llm_fake.py`, `sqlite_cache.py` | Xong; `llm_openai` chỉ kiểm bằng chạy thật với `llama-server` |
| `api/app.py`, `cli.py` | Xong v0.1; API có test |
| `web/` | Xong v0.1: reader reflow + KaTeX, song ngữ, đồng bộ cuộn, vệt đánh dấu 2 panel, sửa thuật ngữ. v0.1-reader: viewer pdf.js (lớp chữ, tìm, zoom, link, mục lục), highlight/ghi chú, nhớ vị trí đọc, xuất PDF; kiểm bằng Chrome headless (CDP) |
| `core/annotations.py`, `adapters/sqlite_annotations.py`, `pdf_export.py` | Xong v0.1-reader; có test (API, store, xuất PDF) |
| `bench/` | Xong cho v0.0 |

**Giới hạn đã biết:**
- Highlight kéo qua hai trang chỉ giữ phần ở trang đầu.
- Chú thích chỉ có ở panel PDF, chưa có ở panel tiếng Việt.

## 11. Quyết định còn mở

1. ~~Model mặc định cho CPU~~: **đã chốt Qwen3-4B-Instruct-2507** Q4_K_M ([kết quả](../benchmark/results/cpu/README.md)).
2. ~~License repo~~: **AGPL-3.0** ([LICENSE](../LICENSE)), tương thích với PyMuPDF.
3. ~~Tầng bản nháp/bản tinh~~: **bỏ opus-mt** (chrF++ 31,9, phá thẻ). Qwen3-1.7B (TTFT 0,75 s) còn là ứng viên cho "chạm để dịch" ở v0.2.
