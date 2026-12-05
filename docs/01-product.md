# ScholarFlow: Sản phẩm (bài toán, người dùng, pain point, giải pháp, scope)

*Cập nhật 2026-11-16 · Bộ tài liệu: **01 Sản phẩm** · [02 Kiến trúc](02-architecture.md) · [03 Nghiên cứu & đánh giá](03-research-and-evaluation.md) · [04 Giải pháp](04-solution.md)*

> Tài liệu này hợp nhất PRD gốc (hướng SaaS/server) với định hướng mới (local, CPU-only, dịch theo vị trí đọc). Ý nào của PRD gốc còn đúng thì được giữ lại (mục 7). Các ý khác đã bị thay thế hoặc hoãn, kèm lý do.

---

## 1. Bài toán

> **Mở một cuốn sách kỹ thuật tiếng Anh và đọc ngay bằng tiếng Việt: offline, miễn phí, chỉ cần CPU, không vỡ công thức, thuật ngữ đúng ngữ cảnh.**

| | |
|---|---|
| **Ràng buộc** | Miễn phí cho mọi người (không bắt buộc API key), chạy CPU-only, độ trễ cảm nhận tối thiểu |
| **Tính chất dự án** | Demo mã nguồn mở, không thương mại. Mục tiêu là một đóng góp kỹ thuật thật, không phải toy |
| **Nguyên tắc** | Nhanh > rẻ > tiện. Người đọc không cần *cả cuốn* được dịch xong, chỉ cần **đoạn đang đọc có sẵn khi mắt nhìn tới** |

## 2. Người dùng

| Nhóm | Nhu cầu | Trong v0.1? |
|---|---|---|
| **Kỹ sư / nghiên cứu viên** đọc sách chuyên khảo 300–800 trang (ML, Toán, CS) | Đọc nhanh, thuật ngữ chuẩn, giữ nguyên thuật ngữ quen thuộc bằng tiếng Anh | **Có**, nhóm chính |
| **Sinh viên / nghiên cứu sinh** đọc giáo trình và paper nhiều công thức | Công thức không vỡ, máy yếu cũng chạy được, miễn phí | **Có** |
| Người đọc sách phi hư cấu (kinh tế, quản trị), thích nghe sách | Dịch nhiều định dạng, đọc audio | Không, hoãn sang sau v0.3 |

Bối cảnh thị trường và đối thủ: xem [03 §6](03-research-and-evaluation.md#6-đối-thủ-và-nhu-cầu).

## 3. Pain point đã kiểm chứng bằng thí nghiệm

**Thiết lập** (2026-11-16, chi tiết và cách chạy lại ở [`experiments/tool-eval/FINDINGS.md`](../experiments/tool-eval/FINDINGS.md)):
- Sách *Deep Learning* (Goodfellow et al.), trang 228–237 (§6.5 Back-propagation). PDF số, font Computer Modern.
- Hai công cụ mã nguồn mở mạnh nhất hiện có: **pdf2zh-next (BabelDOC)**, khoảng 38k sao ở repo gốc PDFMathTranslate, và **bilingual_book_maker** (khoảng 9.9k sao).
- Cùng model `gpt-4o-mini`.

| # | Pain point | Bằng chứng | Nguyên nhân gốc |
|---|---|---|---|
| **P1** | **Công thức trong dòng vỡ** | pdf2zh: `XW⁽¹⁾`, `2λW⁽ⁱ⁾` mất chỉ số trên, hiển thị thành `W()` cộng một chữ `i` lạc dòng. bbm: công thức bị băm thành ký tự rời. Display math thì cả hai giữ đúng | Dịch đè lên PDF, hoặc ép thành text phẳng; không có biểu diễn LaTeX |
| **P2** | **Dàn trang tiếng Việt hỏng** | Ngắt dòng **giữa âm tiết** ("tầ / ng", "tí / nh"); số hình dính chữ ("muốn 6.11tính") | Bộ dàn trang PDF thiết kế cho chữ CJK |
| **P3** | **Thuật ngữ sai ngữ cảnh và bị nhân ra cả cuốn** | "Deep **Feedforward** Networks" → "…**Hồi Tiếp**"; "regularization **term**" → "**thuật ngữ** điều chỉnh"; "automatic **differentiation**" → "**phân biệt** tự động"; "maximum likelihood" → "khả năng / xác suất tối đa" | **Glossary tự trích (78 mục) của pdf2zh chứa chính các bản dịch sai** rồi áp chúng nhất quán; không có bước kiểm duyệt |
| **P4** | **Code và tham chiếu vỡ** | `cross_entropy` → "giao entropy _" | Không bảo vệ tên hàm và tham chiếu khi dịch |
| **P5** | **Phụ thuộc API key** | Khoảng $0.013 cho 10 trang (≈ $1 cho cuốn 800 trang). Rẻ, nhưng vẫn cần key, mạng và tài khoản | Mặc định dùng LLM cloud |
| **P6** | **Phải chờ** | Khoảng 2m20s cho 10 trang; phải dịch xong cả file rồi mới đọc được | Xử lý theo lô |

**Giới hạn của bằng chứng:** chỉ 10 trang, 1 sách, 1 model rẻ. Model mạnh hơn sẽ bớt P3, nhưng không sửa được P1, P2, P4 vì đó là lỗi kiến trúc.

**Pain point trong PRD gốc nay không còn đúng hoặc chỉ là thứ yếu:**
- "LLM tự tóm tắt khi dịch dài": đã giải bằng cách dịch theo từng đoạn. Giới hạn output 4.096–8.192 token là của các thế hệ model cũ.
- "Chrome không dịch được PDF": vẫn đúng về kỹ thuật, nhưng là vấn đề phụ. Extension để v0.2.

## 4. Định nghĩa "nhanh" theo trải nghiệm đọc

| Chỉ số | Mục tiêu | Ghi chú |
|---|---|---|
| **TTFP:** mở sách → đoạn đầu có tiếng Việt | **< 2 giây** | Đoạn trên màn hình được ưu tiên tuyệt đối |
| **Tốc độ dịch ổn định** | **≥ tốc độ đọc** | Sách kỹ thuật ~1,5–3 phút/trang (~500 từ), tức khoảng **8–12 token tiếng Việt/giây**. *Ước lượng, cần đo* |
| **Mở lại trang đã đọc** | Tức thì | Cache bền vững |

Nếu dịch nhanh hơn tốc độ đọc và luôn đi trước vài trang, người đọc không phải chờ sau đoạn đầu tiên. Khi đó CPU-only là khả thi.

## 5. Giải pháp

### 5.1 Hình thái

Web app chạy local:

```
scholarflow open book.pdf   →   trình duyệt mở localhost
                                trái: PDF gốc (PDF.js) · phải: bản tiếng Việt reflow (HTML + KaTeX)
```

Model chạy local trên CPU (llama.cpp). API cloud chỉ là tùy chọn. Không có server hay tài khoản. Kiến trúc chi tiết ở [02](02-architecture.md).

### 5.2 Giải pháp cho từng pain point

| Pain point | Giải pháp |
|---|---|
| P1 | Công thức thành LaTeX, che bằng `<mK/>` khi dịch, hiển thị bằng KaTeX. Display math: cắt ảnh từ trang gốc (không OCR) |
| P2 | Bản đọc **reflow HTML**, trình duyệt tự ngắt dòng tiếng Việt đúng; không dịch đè lên PDF |
| P3 | Glossary 3 tầng có kiểm duyệt (5.4); kiểm lỗi thuật ngữ rồi dịch lại kèm phản hồi |
| P4 | Che code (`<cK/>`) và tham chiếu "Figure 6.11", "(6.56)" (`<rK/>`) như công thức |
| P5 | Model local trên CPU, không cần key |
| P6 | Dịch theo vị trí đọc, streaming, dịch trước 1–2 trang (5.3) |

### 5.3 UX: nhanh, rẻ, tiện trên CPU

1. **Ưu tiên theo vị trí đọc và dịch trước:** thời gian người dùng đọc che đi thời gian máy dịch.
2. **Streaming:** chữ hiện dần ngay trong đoạn văn, không có màn hình chờ.
3. **Đồng bộ 2 panel:** cuộn panel phải thì panel trái theo cùng trang; rê chuột hoặc bấm một đoạn thì khung đoạn gốc sáng lên (giữ từ PRD gốc).
4. **Bản nháp trước, bản tinh sau** *(quyết sau benchmark)*: model rất nhỏ cho bản nháp tức thì, model 1,5–4B thay bản tinh vào những đoạn đang không nằm trên màn hình.
5. **Ba chế độ đọc:** tiếng Việt hoàn toàn / song ngữ / **chạm để dịch** (chỉ dịch đoạn được chạm, gần như không tốn tài nguyên).
6. **Không chặn đọc chỉ để lập glossary:** không có bước đọc trước cả cuốn.

### 5.4 Glossary (bài học từ P3)

Giữ ý tưởng 3 chế độ hiển thị thuật ngữ từ PRD gốc:
- `TRANSLATE`: dịch hẳn.
- `PARENTHETICAL`: "chính sách (policy)".
- `KEEP_EN`: giữ tiếng Anh, có tooltip.

Thay đổi nguồn thuật ngữ: **glossary tự động không kiểm duyệt nhân lỗi ra cả cuốn**. Thuật ngữ đến từ 3 tầng, ưu tiên từ trên xuống:

1. **Người dùng:** sửa trên UI, áp cho cả cuốn, chỉ dịch lại những đoạn bị ảnh hưởng.
2. **Glossary hạt giống Toán/ML/CS Anh→Việt** (`src/scholarflow/data/glossary_seed.json`), có ghi rõ từ đa nghĩa: term, kernel, field, differentiation, feedforward…
3. **Mục Index cuối sách** (v0.1+): đánh dấu "chưa duyệt", đối chiếu với tầng 2.

## 6. Scope và tính năng

| Tính năng | PRD gốc | Quyết định |
|---|---|---|
| Reader 2 panel đồng bộ, highlight đoạn gốc | FR-02 | **v0.1** |
| Dịch theo vị trí đọc + dịch trước + cache | FR-03 | **v0.1** (thêm streaming, chạy local) |
| Giữ công thức, code, bảng | FR-04 | **v0.1** cho công thức/code/tham chiếu; bảng hiển thị dạng ảnh cắt |
| Glossary 3 chế độ + người dùng sửa | FR-05 | **v0.1** (nguồn thuật ngữ đổi như 5.4) |
| Chặn PDF trên Chrome | FR-01 | **v0.2**: extension chỉ mở reader local |
| EPUB / HTML đầu vào, xuất EPUB / Markdown song ngữ | FR-01, FR-08 | **v0.3** |
| Trợ lý SLM: tóm tắt, hỏi đáp, giải thích công thức | FR-06 | Hoãn (không phục vụ bài toán "đọc ngay") |
| Đọc audio tiếng Việt (TTS) | FR-07 | Hoãn |
| OCR / sách scan, PDF 2 cột | — | Hoãn |
| Server, tài khoản, Postgres/Redis, thu phí | Kiến trúc gốc | **Bỏ** |
| Tự train / chưng cất model | Giải pháp AI gốc | Sau v0.3, dùng dữ liệu do app sinh ra ([03 §5](03-research-and-evaluation.md#5-hướng-tương-lai-từ-thiết-kế-gốc)) |
| Chia sẻ bản dịch sách có bản quyền | — | **Không làm** |

## 7. Tiêu chí hoàn thành v0.1

Đo trên chương 6 sách Goodfellow, CPU laptop 12 luồng:

- [ ] TTFP < 2 giây: **chưa đo trên máy rảnh**. Ước lượng ~2,5 s cho một đoạn ~120 từ = TTFT model 1,9 s (benchmark) + ~0,6 s mở UI (đo với backend giả); heading ngắn nhanh hơn. Khi máy rảnh (`MemAvailable ≥ 3500 MiB`), chạy: `uv run python -m scholarflow.bench ttfp experiments/tool-eval/work/gf_ch6.pdf --gguf <Qwen3-4B.gguf>`
- [x] Tốc độ dịch ổn định ≥ tốc độ đọc: Qwen3-4B sinh 12–14 token/s (benchmark, máy rảnh) so với ngưỡng 8–12
- [x] 0 công thức trong dòng bị vỡ khi hiển thị: 750 cụm toán của chương 6, 0 lỗi KaTeX, kiểm tay mẫu ngẫu nhiên
- [x] Hết các lỗi P3 trong FINDINGS: 0 lỗi trên 19 đoạn chứa term / feedforward / differentiation / likelihood, dịch bằng Qwen3-4B
- [x] Code và tham chiếu giữ nguyên: `cross_entropy` → `<cK/>`, "Figure 6.11" → `<rK/>` (19/19 đoạn giữ đúng thẻ); "(6.56)" là số phương trình display, hiện bằng ảnh cắt

## 8. Lộ trình

| Mốc | Nội dung |
|---|---|
| **v0.0** | Benchmark CPU → chốt model ([03 §3.3](03-research-and-evaluation.md#33-kế-hoạch-benchmark-cpu-v00)) |
| **v0.1** | Reader local, dịch theo vị trí đọc (scope ở mục 6) |
| **v0.2** | Chrome extension mở reader local khi gặp link PDF; "chạm để dịch" |
| **v0.3** | EPUB / HTML đầu vào; xuất EPUB / Markdown song ngữ |
| **Sau** | Chưng cất model 1,5–4B chuyên EN→VI kỹ thuật; TTS; trợ lý hỏi đáp |
