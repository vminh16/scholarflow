# ScholarFlow: Giải pháp kỹ thuật theo từng phiên bản

*Cập nhật 2026-11-18 · Bộ tài liệu: [01 Sản phẩm](01-product.md) · [02 Kiến trúc](02-architecture.md) · [03 Nghiên cứu & đánh giá](03-research-and-evaluation.md) · **04 Giải pháp***

> **Cách đọc.** Mỗi phiên bản có một **mục tiêu đo được** và chia thành các bài toán con. Mỗi bài toán con gồm:
> - **Phương pháp:** làm cụ thể thế nào (thuật toán, tham số).
> - **Căn cứ:** paper hoặc bằng chứng nào ủng hộ.
> - **Đã loại:** phương án khác và vì sao bỏ.
> - **Rủi ro**, và **Đo:** cách biết là đã đạt.
>
> Nguồn chi tiết và URL nằm trong [`research/notes/`](research/notes/). Bằng chứng thí nghiệm của dự án nằm ở [`experiments/tool-eval/FINDINGS.md`](../experiments/tool-eval/FINDINGS.md).

---

## 0. Tổng quan

| Phiên bản | Mục tiêu đo được | Kỹ thuật chính | Căn cứ chính |
|---|---|---|---|
| **v0.0** Benchmark | Chọn được model mặc định cho CPU, có số đo | Bộ test nhỏ có nhãn; quét 4–5 model GGUF/CT2; luật quyết định | WMT25 EN→VI, WMT25 Terminology, MedEV |
| **v0.1** Reader local | Đọc chương 6 Goodfellow: TTFP < 2s, không vỡ công thức, hết lỗi P3 | Heuristic font → LaTeX + thẻ; glossary trong prompt; kiểm lỗi rồi dịch lại kèm phản hồi; scheduler theo vị trí đọc; reflow HTML | pdf2zh `vflag`, BabelDOC, WMT25 Terminology, Tu 2016 / HalOmi, Hanneman & Dinu 2020 |
| **v0.1-reader** Trình đọc PDF cơ bản | Bôi đen, tìm kiếm, zoom, mục lục, highlight và ghi chú; nhớ vị trí đọc; không sửa file gốc | Viewer của pdf.js sau một adapter; lớp chú thích riêng; Repository SQLite; xuất bản sao bằng PyMuPDF | Evince (tính năng), pdf.js |
| **v0.1.1** Đọc không cuốn chiếu | Nhảy chương bất kỳ: chữ đầu tiên < 2,5 s; lướt không đốt CPU vào thân bài | Hủy đoạn đang dịch khi nhảy xa; phân biệt lướt/đọc ở client; breadcrumb mục lục trong prompt; kích thước thật từng trang | SubDocTrans; hành vi đọc sách chuyên khảo |
| **v0.2** Extension + chạm để dịch | Mở link PDF trên Chrome là vào reader; dịch theo yêu cầu dưới 1s | Mẫu pdf.js MV3 (DNR + webNavigation); hàng đợi ưu tiên tức thì; (tùy chọn) bản nháp/bản tinh | pdf.js extension, CTranslate2 benchmark |
| **v0.3** EPUB / arXiv / nhất quán cả sách | Dịch nguyên một cuốn EPUB; paper arXiv không lỗi công thức | EPUB XHTML/MathML; nguồn LaTeX của arXiv; tóm tắt chương làm ngữ cảnh; glossary từ Index | SubDocTrans, BabelDOC (ngữ cảnh xuyên trang), bilingual_book_maker |
| **v1+** Model riêng, glossary tự mở rộng, scan, TTS | Model 1,5–4B chạy CPU giữ chất lượng của teacher; thuật ngữ tự duyệt ≥ 95% đúng | Trích thuật ngữ C-Value + cổng độ tin cậy; QA mờ + bộ nhớ dịch FTS5; chưng cất chọn lọc + SFT tăng trọng số thẻ + preference optimization trên sửa đổi của người dùng; VLM cho scan | MT-PATCHER, Myung 2024, Berger 2025, Attieh 2026, Hunyuan-MT report, PaddleOCR-VL |

**Những phương án đã loại cho toàn dự án** (lý do chi tiết ở 03 §2):

| Phương án | Vì sao loại |
|---|---|
| Seq2Seq NMT nhỏ (EnViT5 / NLLB-600M) làm engine chính | Lập luận "0% bỏ sót" sai (Tu 2016; HalOmi dùng chính NLLB-600M để sinh lỗi bỏ sót). NLLB đứng cuối WMT25 EN→VI (0.303). NMT nhỏ chỉ đạt 17–72% term accuracy ở WMT25 Terminology. NLLB là CC-BY-NC |
| Dịch đè lên PDF (kiểu pdf2zh) | Gây trực tiếp P1, P2 (đã đo) |
| Glossary tự trích không kiểm duyệt | Gây P3: glossary 78 mục của pdf2zh chứa và nhân lỗi ra cả cuốn (đã đo) |
| Constrained decoding cứng cho thuật ngữ (Hokamp & Liu 2017; Post & Vilar 2018) | Đảm bảo có thuật ngữ nhưng làm hỏng độ trôi chảy và trật tự từ, và giải mã chậm. DuTerm (WMT25) cho thấy xử lý linh hoạt theo ngữ cảnh tốt hơn |
| DocLayout-YOLO / OCR cho PDF số | AGPL, cần GPU để nhanh, trong khi PDF số đã có lớp text. Để dành cho sách scan (v1+) |
| CDM để đo display math dạng crop | CDM so LaTeX dự đoán với LaTeX chuẩn; ảnh crop không có LaTeX dự đoán |

---

## v0.0: Benchmark và bộ test (cổng quyết định)

> **Trạng thái: xong (2026-11-16).** S0.1 làm trên D2L (250 mục, bản nháp LLM được chấp nhận hàng loạt, chưa duyệt từng mục) thay cho Goodfellow. S0.2 chọn **Qwen3-4B-Instruct-2507** ([kết quả](../benchmark/results/cpu/README.md)). Còn nợ: COMET, đo vòng dịch lại, nhãn ~100 cụm inline math cho parser (chuyển sang v0.1).

### S0.1 Bộ test nhỏ có nhãn

**Phương pháp**
- **Văn bản:** 10 trang Goodfellow (§6.5) đã dùng trong FINDINGS, cộng 1 chương của một sách LaTeX khác ngoài ML (ví dụ xác suất, tối ưu), cộng 5 trang một luận văn xuất từ Word (font Cambria Math).
- **Nhãn cho từng đoạn:**
  - Bản dịch tham chiếu: model mạnh dịch, người sửa lại.
  - Danh sách thuật ngữ kèm chính sách (`TRANSLATE` / `PARENTHETICAL` / `KEEP_EN`), **tách riêng nhóm từ đa nghĩa** (term, feedforward, differentiation, likelihood, kernel, field…).
  - Khoảng 100 cụm inline math có LaTeX chuẩn, để đo parser.

**Căn cứ**
- WMT25 Terminology đo term accuracy và độ nhất quán, và có đối chứng **Random-Term** để tách tác dụng của "có thuật ngữ đúng" với tác dụng của "thấy một phần đáp án".
- Myung et al. (WMT 2024) đề xuất metric **Wterms** cho chế độ mở ngoặc.
- OmniDocBench định nghĩa các metric cho parser (edit distance thứ tự đọc, CDM cho công thức).
- Không có benchmark EN→VI cho văn bản khoa học (03 §3.1), nên phải tự dựng.

**Đo:** dùng chính bộ này cho v0.0, v0.1 và mọi thay đổi model về sau (kiểm thử hồi quy).

### S0.2 Quét model trên CPU

**Phương pháp**
- **Runtime:**
  - `llama-server` (llama.cpp), GGUF `Q4_K_M`, `--threads` bằng số lõi vật lý.
  - Qwen3 tắt chế độ suy nghĩ (`/no_think`) vì dịch không cần suy luận.
  - opus-mt-en-vi chạy CTranslate2 `int8`.
- **Ứng viên:** Qwen3-1.7B, Qwen3-4B, Gemma 3 4B, một model 7B chuyên dịch (Hunyuan-MT-7B hoặc Seed-X-7B), opus-mt-en-vi.
- **Prompt:** dùng đúng prompt của `core/pipeline.py`, gồm glossary, đoạn trước làm ngữ cảnh, và thẻ.
- **Đo cho mỗi model:**
  - Tốc độ: token/giây (prompt và sinh), TTFP cho một đoạn ~120 từ.
  - Chất lượng: chrF++, COMET-22, term accuracy theo chính sách, tỷ lệ giữ thẻ, số lỗi P3 còn lại.

**Căn cứ**
- WMT25 EN→VI (sơ bộ, tự động): LLM 7B trở lên ≫ NLLB.
- MedEV: model 0.5B dịch thiếu hoặc lạc đề, còn 8–9B đạt XCOMET 0.81–0.83. Ngưỡng an toàn khoảng 1,5–4B trở lên.
- Lingua Custodia (WMT25): model 4B dù đã SFT + GRPO chỉ đạt 70.2% term accuracy. Model nhỏ có rủi ro thật, phải đo chứ không giả định.

**Luật quyết định**
1. **Đạt tốc độ:** sinh ≥ tốc độ đọc (~8–12 token/giây, 01 §4) và TTFP < 2s.
2. **Đạt chất lượng:** 0 lỗi P3 và giữ thẻ ≥ 99% *sau* vòng kiểm lỗi.
3. **Chọn model:** model nhỏ nhất đạt cả 1 và 2 là mặc định. Nếu model đạt 2 không đạt 1, dùng hai tầng: opus-mt cho bản nháp, model đạt 2 cho bản tinh (v0.2).

**Rủi ro:** không model nào đạt 2 trên CPU. Khi đó mặc định chuyển sang endpoint tùy chọn (free tier) cho người có mạng, và v1+ (chưng cất) trở thành ưu tiên.

---

## v0.1: Reader local, dịch theo vị trí đọc

**Mục tiêu:** tiêu chí ở [01 §7](01-product.md#7-tiêu-chí-hoàn-thành-v01).

> **Trạng thái: xong, trừ phép đo TTFP trên máy rảnh** (tiêu chí ở 01 §7). S1.1–S1.7 đã hiện thực; khác kế hoạch:
> - S1.1: cụm toán 2D trong dòng không dùng ảnh cắt dự phòng; phân số dựng bằng `\frac` từ baseline, cụm phức tạp hơn (căn, ma trận) chỉ xấp xỉ. Chưa có ghi đè font theo từng sách.
> - S1.2: đoạn dài hơn ~600 ký tự được cắt tại ranh giới câu (một đoạn 2.000 ký tự tốn ~80 s CPU cho mỗi lượt dịch lại). Chưa dùng StructTreeRoot.
> - S1.3: thử đặt ngữ cảnh trong thẻ `<context>` làm Qwen3-4B kém đi ([benchmark lần 2](../benchmark/results/cpu/README.md)), giữ prompt cũ. Chưa dùng GBNF.
> - S1.4: `core/qa.py` đã chuẩn hóa Unicode NFC khi kiểm thuật ngữ và bắt ký tự CJK lọt vào bản dịch; chưa có bộ phát hiện ngôn ngữ Latinh ngoài tiếng Việt (từng gặp "Communauté"). Có sẵn `python -m scholarflow.bench ttfp` (kèm chốt bảo vệ RAM 3500 MiB) để đo TTFP end-to-end.
> - S1.6: block lỗi (ví dụ `llama-server` chưa sẵn sàng) tự thử lại sau 10 s.

### S1.1 Trích văn bản và công thức trong dòng (giải P1)

**Phương pháp**
1. **Lấy span:** PyMuPDF `get_text("dict")`, tắt cờ giữ ligature. Mỗi span có font, cỡ chữ, origin, bbox.
2. **Phân loại span là toán.** Một span là toán nếu thỏa ít nhất một điều kiện:
   - **Font** (bỏ tiền tố subset `ABCDEF+`) khớp `CMMI|CMMIB|CMSY|CMBSY|CMEX|MSBM|MSAM|EU[FS]M|rsfs|.*Math|Symbol|MT(Extra|Symbol)`.
   - **Unicode** thuộc nhóm `Sm` (toán tử) hoặc là chữ Hy Lạp (U+0370–03FF).
   - **Chỉ số:** cỡ chữ < 0.8 × cỡ thân bài của dòng *và* liền kề một span toán. Lệch baseline lên thì là `^{}`, xuống thì là `_{}`.

   Gộp span: các span ngắn chỉ chứa `=+−()[]{},.0-9` hoặc `max|min|log|exp|tanh` nằm giữa hai span toán được nhập vào cùng một cụm. Theo dõi dấu ngoặc để không cắt ngang cụm.
3. **Chuyển thành LaTeX:**
   - Bảng ánh xạ glyph→LaTeX (Hy Lạp, ∇, ∈, ≤, ∑, …).
   - Bao các chữ cái của font đậm-nghiêng (`CMMIB`) bằng `\boldsymbol{}`.
   - Bao chỉ số trên và dưới theo baseline.
   - **Dự phòng:** nếu cụm có cấu trúc 2D (phân số, căn thì cao hơn 1.6 × dòng) hoặc ký tự không có Unicode (CID), không cố đoán LaTeX nữa. Cụm đó thành `<mK/>` với giá trị là **ảnh cắt inline** của bbox (cùng cơ chế với display math), nên không bao giờ hiển thị sai.
4. **Che bằng thẻ:** `TagWriter` sinh `<mK/>` (toán), `<cK/>` (code: font `CMTT|ComputerModernTypewriter|CMUTypewriter|.*Mono|Courier`), `<rK/>` (regex tham chiếu: `(Figure|Fig\.|Table|Section|Chapter|Equation|Eq\.|Algorithm)\s+\d+(\.\d+)*` và `\(\d+\.\d+\)`).
5. **Ghi đè theo từng sách:** cho phép regex font/ký tự riêng cho mỗi cuốn trong file cấu hình.

**Căn cứ**
- pdf2zh `vflag` (`converter.py`) dùng đúng các tín hiệu này: regex font, Unicode `Sm`/Hy Lạp, ngưỡng chỉ số 0.79, theo dõi ngoặc, và placeholder `{vN}`.
- BabelDOC thêm phát hiện chỉ số qua phương sai cỡ chữ và lệch baseline, và cho người dùng ghi đè (`--formular-font-pattern`). Cả hai tool đều cần ghi đè, nghĩa là mặc định của chúng không đủ.
- Khác pdf2zh: **không** dùng `.*Ital`. Issue #606 của pdf2zh cho thấy luật này biến chữ nghiêng thường thành toán.
- Quan sát trên Goodfellow (02 §6): chỉ số dùng `CMR8` cỡ ~9.4pt so với thân bài 12.9pt (tỷ lệ 0.73), lệch baseline ~4pt; code dùng `ComputerModernTypewriter`.

**Đã loại:**
- OCR toán (UniMERNet) cho mọi cụm: chậm trên CPU, và PDF số đã có glyph.
- DocLayout-YOLO: AGPL, cần GPU.

**Rủi ro:** PDF do nhà xuất bản dàn lại bằng font Times/STIX, và biến số gõ bằng chữ nghiêng thường trong file Word, sẽ bị bỏ sót (heuristic font không phân biệt được với chữ nhấn mạnh). Hai loại này để v1+ (bộ phát hiện học máy).

**Đo:** precision/recall của việc phát hiện cụm inline trên ~100 nhãn; CDM giữa LaTeX trích được và LaTeX chuẩn; mục tiêu 0 cụm vỡ khi hiển thị nhờ dự phòng ảnh cắt.

### S1.2 Dựng đoạn văn, thứ tự đọc, display math

**Phương pháp**
- **Bỏ header/footer:** block ngắn ở ~6% đầu trang; block chỉ gồm chữ số (số trang); ảnh mỏng < 5pt (đường kẻ).
- **Gộp block thành đoạn:** PyMuPDF cắt một đoạn thành nhiều block 1–7 dòng. Gộp hai block liên tiếp nếu: cùng loại, khoảng cách dọc ≤ 1 dòng, và dòng đầu của block sau **không thụt lề**. Bỏ gạch nối cuối dòng khi chữ tiếp theo viết thường.
- **Gộp đoạn qua trang:** block cuối trang N không kết thúc bằng `.?!:` và block đầu trang N+1 bắt đầu bằng chữ thường thì gộp làm một trước khi dịch.
- **Display math:** các block có > 50% ký tự toán, nằm cùng một dải dọc (khoảng cách < 6pt), gộp lại thành một block `display_math`, kể cả số phương trình "(6.56)". Hiển thị bằng **ảnh cắt từ trang gốc** (`get_pixmap(clip=bbox+lề 4pt, dpi=2×)`), cache theo id.
- **Thứ tự đọc:** dùng cây cấu trúc (StructTreeRoot) nếu PDF có tag; nếu không, sắp theo (y, x) cho sách một cột. Hai cột để sau v0.1.

**Căn cứ**
- BabelDOC vẫn để "đoạn văn qua trang/qua cột" trong roadmap, và có lỗi gộp nhầm tác giả với tài liệu tham khảo. Heuristic gộp qua trang là phần dự án tự làm, đóng góp được ngược lại (03 / notes Q5).
- MinerU dùng Tagged PDF cho thứ tự đọc khi có.
- Cắt vùng bằng PDF.js hoặc PyMuPDF là kỹ thuật đã được tài liệu hóa (Nutrient, EmbedPDF). Lưu ý chừa lề vì khung công thức hay cắt mất ngoặc lớn và số phương trình.

**Đã loại:** XY-Cut++ / LayoutReader cho v0.1. Sách một cột chưa cần, và LayoutReader có độ trễ cao (theo chính paper XY-Cut++).

**Đo:** edit distance thứ tự đọc trên 10 trang test (định nghĩa của OmniDocBench); số đoạn bị cắt sai (đếm tay).

### S1.3 Dịch từng đoạn với glossary trong prompt (giải P3, P4)

**Phương pháp**
- **Prompt** (`core/pipeline.py`):
  - System: dịch trọn vẹn, chép mỗi thẻ đúng một lần, theo glossary, "term" trong toán là "số hạng".
  - User: các mục glossary khớp trong đoạn, kèm *dạng hiển thị* theo chính sách.
  - Đoạn trước làm ngữ cảnh (không dịch).
  - Đoạn cần dịch.
- **Giải mã:** temperature 0.1, streaming.
- **(Tùy chọn, rẻ)** Ngữ pháp GBNF của llama.cpp cấm sinh thẻ không có trong nguồn. Ngữ pháp này chỉ đảm bảo *tồn tại*, không đảm bảo *đúng vị trí*.

**Căn cứ**
- **WMT25 Terminology:** LLM có glossary trong prompt đạt 97–99% term accuracy cấp câu mà không giảm chất lượng (o3-term-guide 99.1%; baseline GPT-4.1-nano 90.7%). Ban tổ chức ghi nhận có "rất ít đánh đổi" giữa tuân thuật ngữ và chất lượng chung.
- **arXiv 2509.15640 (y khoa EN→VI):** gợi ý từ điển trong prompt cải thiện BLEU/XCOMET cho LLM 1–9B.
- **SubDocTrans (Findings EMNLP 2025):** bổ sung tri thức nhiều độ hạt vào prompt thay vì nhồi cả tài liệu. Dự án dùng mức "thuật ngữ + đoạn lân cận".
- **Hanneman & Dinu (WMT 2020):** đặt thẻ đúng là hành vi *học được*, không phải đảm bảo của kiến trúc. Vì vậy cần kiểm lỗi (S1.4).

**Đã loại:** constrained decoding cứng (lý do ở mục 0); dịch nhiều đoạn trong một lần gọi (tăng TTFP, và WMT25 cấp tài liệu tụt xuống 79–84%).

**Đo:** term accuracy theo chính sách và đối chứng Random-Term trên bộ S0.1; Wterms cho `PARENTHETICAL`.

### S1.4 Kiểm lỗi tự động và dịch lại kèm phản hồi (giải P1, P3, P4, chống bỏ sót)

**Phương pháp** (`core/qa.py`, `TranslationService`). Sau mỗi lần dịch, kiểm tra:
1. **Multiset thẻ** của nguồn và đích phải bằng nhau.
2. **Thuật ngữ:** mỗi thuật ngữ khớp phải có `expected()` trong bản dịch (so sau chuẩn hóa NFC).
3. **Tỷ lệ độ dài** ký tự (bỏ thẻ) trong khoảng [0.5, 3.0] với đoạn ≥ 40 ký tự.
4. **(v0.1+)** Ngôn ngữ đầu ra là tiếng Việt; số câu chênh không quá ±1.

Nếu lỗi: phát sự kiện `reset`, đưa danh sách lỗi vào prompt rồi dịch lại, tối đa 2 lần. Hết lượt thì đánh dấu `flagged`, không cache, và hiển thị lỗi cho người đọc.

**Căn cứ**
- Mọi kiến trúc đều có bỏ sót/ảo giác: Tu et al. 2016 (coverage), HalOmi (NLLB-600M), Guerreiro et al. 2023 (cả NMT lẫn LLM). Vì vậy cần **phát hiện và sửa**, không thể giả định là không có.
- Taxonomy lỗi của LLM dịch (arXiv 2510.24073): lỗi "lệch khỏi chỉ dẫn" (trả lời thay vì dịch, thêm bình luận) bắt được bằng kiểm tra ngôn ngữ và độ dài.
- DuTerm (WMT25) cần thêm bước LLM hậu biên tập để đạt 98.2%. Dịch lại kèm phản hồi là phiên bản rẻ của ý đó, không cần thêm model.

**Rủi ro:** dịch lại làm tăng độ trễ cho đoạn lỗi. Giảm thiểu bằng cách đoạn đó vẫn hiện bản đang stream, và lần thử lại chạy khi đoạn còn ngoài màn hình nếu được.

**Đo:** tỷ lệ đoạn đạt ngay lần đầu, sau lần 1, sau lần 2; tỷ lệ `flagged`; tỷ lệ giữ thẻ trước và sau kiểm lỗi.

### S1.5 Glossary 3 tầng (bài học từ P3)

**Phương pháp**
- **Hợp nhất** `seed ∪ user`, người dùng thắng. Khớp bằng Aho-Corasick, nguyên từ, ưu tiên cụm dài nhất (`regularization term` thắng `regularization`).
- **Seed** (`data/glossary_seed.json`): cụm Toán/ML đã chuẩn hóa, ưu tiên các *cụm* chứa từ đa nghĩa ("regularization term" → "số hạng chính quy hóa"), không ánh xạ từ đơn đa nghĩa ("term").
- **Sửa trên UI** → khóa cache đổi theo dấu vân tay của thuật ngữ → chỉ dịch lại những đoạn bị ảnh hưởng.

**Căn cứ**
- Thí nghiệm của dự án: glossary tự trích của pdf2zh chứa đúng các bản dịch sai rồi áp chúng nhất quán.
- Myung et al.: ba chế độ hiển thị (dịch hẳn / mở ngoặc / giữ nguyên) là bài toán có thật, đo bằng Wterms.
- WMT25: độ nhất quán cấp tài liệu là điểm yếu (79–84%). Glossary cố định cả cuốn là cách trực tiếp nhất.

**Đo:** số lỗi P3 trên bộ test; độ nhất quán thuật ngữ trong một chương.

### S1.6 Lập lịch theo vị trí đọc và độ trễ (giải P6)

**Phương pháp** (`core/scheduler.py`)
- **Vị trí đọc:** client báo block đầu tiên đang thấy (`IntersectionObserver`, debounce 150ms). Với người đọc không đi tuần tự, xem v0.1.1 (S1.8–S1.11).
- **Cửa sổ dịch:** `[trang đọc − 1, trang đọc + 2]`. Trong cửa sổ, chọn block có khóa `(i < focus, |i − focus|)` nhỏ nhất: phía trước trước, gần trước.
- **Worker:** `workers = 1` cho CPU. Một request llama.cpp tận dụng hết lõi; chạy song song chỉ chia nhỏ băng thông bộ nhớ.
- **Streaming** token qua SSE. Cache SQLite với khóa `(prompt version, model, đoạn, câu cuối của đoạn trước, vân tay thuật ngữ)`.
- **(Kiểm chứng ở v0.0)** Bật cache prompt của `llama-server` để phần system prompt chung không phải xử lý lại, giúp giảm TTFP.

**Căn cứ:** đây là thiết kế "viewport-driven" của bản gốc, giữ nguyên ý, chuyển sang chạy local. CTranslate2 và llama.cpp đều bị giới hạn bởi băng thông bộ nhớ trên CPU (03 / notes: L4 ~300 GB/s so với 4090 ~1.000 GB/s; CPU laptop thấp hơn nhiều). Vì vậy tối ưu *thứ tự* quan trọng hơn tối ưu *song song*.

**Đo:** TTFP; % thời gian người đọc phải chờ khi giả lập cuộn ở tốc độ đọc 2 phút/trang.

### S1.7 Reader reflow (giải P2)

**Phương pháp**
- HTML có `lang="vi"`; CSS `word-break: normal; hyphens: manual`, để trình duyệt ngắt dòng theo khoảng trắng giữa các âm tiết.
- Inline math render bằng KaTeX (`throwOnError: false`); text từ model chỉ render dạng text node.
- Hai chế độ: tiếng Việt / song ngữ.
- Đồng bộ 2 panel bằng công thức nội suy theo block (02 §7).

**Căn cứ:** lỗi ngắt giữa âm tiết của pdf2zh đến từ bộ dàn trang PDF làm cho chữ CJK (FINDINGS). Reflow chuyển việc ngắt dòng cho trình duyệt, nơi đã hỗ trợ tiếng Việt sẵn.

**Đo:** 0 trường hợp ngắt giữa âm tiết (kiểm tra tự động: không có dòng nào bắt đầu bằng phần sau của một âm tiết bị cắt).

---

## v0.1-reader: Tính năng cơ bản của một trình đọc PDF

**Mục tiêu đo được:** trong panel PDF, người đọc làm được những việc quen thuộc như ở Evince: bôi đen và copy chữ, tìm kiếm, zoom, mục lục ở thanh bên, bấm link trong sách, highlight và ghi chú. Mở lại sách thì về đúng trang và mức zoom lần trước, chú thích vẫn còn. **File PDF gốc không bao giờ bị sửa.**

**Trạng thái (2026-11-19): đã làm R1–R6.** Khác kế hoạch: tab "Kết quả tìm" chưa có (thanh công cụ hiện số kết quả và nút trước/sau); highlight qua hai trang chỉ giữ phần trang đầu.

**Hiện trạng trước khi làm:** `PdfPane` chỉ vẽ mỗi trang thành canvas, không có lớp chữ. Vì vậy không chọn, copy hay tìm được chữ, và link không bấm được.

**Tham khảo:** Evince (trình đọc mặc định của GNOME) cho danh sách tính năng; pdf.js 4.10 (`pdfjs-dist/web/pdf_viewer.mjs`, đã cài sẵn) cho phần cài đặt.

### Ranh giới backend / frontend

Quy tắc chung: **cái gì chỉ là hiển thị và tương tác với PDF thì nằm hoàn toàn ở frontend. Backend chỉ làm hai việc là lưu trữ bền vững và ghi file PDF.**

| Tính năng | Nơi làm | Cách làm |
|---|---|---|
| Bôi đen, copy chữ | Frontend thuần | Lớp chữ của pdf.js (`TextLayerBuilder`) |
| Tìm kiếm (Ctrl+F), danh sách kết quả | Frontend thuần | `PDFFindController`. Tìm trên lớp chữ của PDF gốc, không gọi backend |
| Zoom (vừa chiều rộng, vừa trang, %), gõ số trang | Frontend thuần | `PDFViewer.currentScaleValue`, `currentPageNumber` |
| Link trong sách, quay lại / tiến tới (Alt+←/→) | Frontend thuần | `PDFLinkService`, `PDFHistory` |
| Mục lục ở thanh bên | Frontend thuần | `pdfDocument.getOutline()` |
| Kích thước thật từng trang | Frontend thuần | `PDFViewer` tự xử lý (thay cho S1.11) |
| Highlight, ghi chú: vẽ và sửa | Frontend | Lớp chú thích riêng của app, xem R3 |
| Highlight, ghi chú: lưu | **Backend** | `AnnotationStore`, xem R4 |
| Nhớ trang và mức zoom | **Backend** | Cùng store, xem R4 |
| Xuất "PDF có chú thích" | **Backend** | PyMuPDF ghi ra **bản sao**, xem R5 |

**Vì sao vị trí đọc lưu ở backend, không dùng `localStorage`:** `localStorage` gắn với origin (`127.0.0.1:<port>`). Đổi port hay đổi trình duyệt là mất. Backend đã có thư mục dữ liệu và SQLite cho cache dịch.

### R1 Thay `PdfPane` bằng viewer của pdf.js

**Phương pháp** (`web/src/components/pdf/`)
- Dùng `PDFViewer` + `EventBus` + `PDFLinkService` + `PDFFindController` + `PDFHistory` của `pdfjs-dist/web/pdf_viewer.mjs`, kèm `pdf_viewer.css`. Viewer tự lo việc chỉ vẽ trang gần màn hình, lớp chữ, lớp link và kích thước từng trang.
- **Pattern Adapter / Facade:** chỉ một component `PdfViewer` (cùng hook `usePdfViewer`) được import pdf.js. Phần còn lại của app nói chuyện qua một interface nhỏ của app:
  - `scrollTo(page, yRatio)`: đưa một điểm của trang lên đầu khung;
  - `pageRect(page)`: vị trí và kích thước trang trên màn hình, dùng để vẽ highlight và đồng bộ cuộn;
  - `onScroll(cb)`, `onPageChange(cb)`;
  - `selection()`: chữ đang chọn, kèm các hình chữ nhật đã chuẩn hóa theo trang.

  Lý do: pdf.js đổi API giữa các bản lớn. Nâng cấp hay đổi thư viện thì chỉ sửa một chỗ, và đồng bộ cuộn không phụ thuộc vào nội bộ của pdf.js.
- **Không dùng** ứng dụng viewer đầy đủ của pdf.js (`web/viewer.html`): nó là một app riêng, khó nhúng thành một panel cạnh bản dịch.

**Rủi ro chính:** đồng bộ cuộn hai panel và ô sáng đoạn đang đọc hiện tự tính tọa độ theo trang 1. Phải chuyển sang `pageRect`, nhưng giữ nguyên công thức nội suy theo block (02 §7). **Đo:** cuộn panel phải qua 50 trang, độ lệch ở panel trái < 1 dòng.

### R2 Thanh công cụ và thanh bên

- **Thanh công cụ:** ô số trang / tổng số trang, zoom (−, +, vừa chiều rộng, vừa trang), ô tìm kiếm (Enter / Shift+Enter đi tới kết quả sau / trước), chọn công cụ (Chọn chữ, Highlight, Ghi chú), Xuất PDF.
- **Thanh bên** có 3 tab: **Mục lục** (từ `getOutline()`; bấm để nhảy và đồng thời báo vị trí đọc mới cho scheduler, sẵn cho S1.9 `jump`), **Kết quả tìm**, **Chú thích** (danh sách theo trang, bấm để nhảy).
- Phím tắt theo thói quen Evince: Ctrl+F, Ctrl+±, Alt+←/→, Ctrl+L để nhảy tới trang.
- **Để sau:** ảnh thu nhỏ trang (tốn bộ nhớ với sách 800 trang), hai trang cạnh nhau, chế độ trình chiếu, chế độ đêm.

### R3 Lớp chú thích riêng của app (không dùng bộ chỉnh chú thích của pdf.js)

**Phương pháp**
- Chọn chữ trên lớp chữ, bấm Highlight (hoặc dùng công cụ Highlight rồi kéo chọn): lấy `Range.getClientRects()` của vùng chọn, đổi về tọa độ chuẩn hóa `[0, 1]` theo trang (cùng quy ước với `bbox` của Book IR), gộp các hình chữ nhật trên cùng dòng.
- Ghi chú là một highlight có thêm nội dung, hoặc một điểm ghim trên trang. Nội dung hiện trong popover dưới dạng **text node** (không bao giờ dùng `innerHTML`, cùng quy tắc với bản dịch).
- Mỗi trang có một lớp `div` phủ trên canvas để vẽ highlight từ dữ liệu. Không vẽ lên canvas, nên zoom hay vẽ lại trang không làm mất highlight.
- Lưu kèm đoạn chữ được chọn (`quote`) và `block_id` của block Book IR chứa nó. Sau này dùng để hiện chú thích bên panel tiếng Việt.

**Đã loại:** bộ chỉnh chú thích có sẵn của pdf.js (`AnnotationEditorLayer`). Nó chỉ lưu bằng cách ghi thẳng vào file PDF (`saveDocument`), và không có API công khai để nạp lại chú thích từ JSON. Như vậy hoặc phải sửa file gốc (đổi hash, mất cache parse và cache dịch), hoặc phụ thuộc vào định dạng nội bộ có thể đổi giữa các phiên bản.

**Rủi ro:** lớp chữ của pdf.js không khớp tuyệt đối với glyph trên canvas, nên highlight có thể lệch vài pixel với font lạ. **Đo:** highlight 20 dòng ở mức zoom 100% và 200%, lệch không quá 2 px.

### R4 Lưu chú thích và vị trí đọc (backend)

**Phương pháp** (pattern **Repository**, giống `TranslationCache`)
- `core/models.py`: `Annotation(id, book_id, page, kind, rects, color, quote, note, block_id, created, updated)` và `ReaderState(book_id, page, scale)`.
- `core/ports.py`: port `AnnotationStore` với `list(book_id)`, `put(annotation)`, `delete(book_id, id)`, `get_state(book_id)`, `put_state(state)`.
- `adapters/sqlite_annotations.py`: lưu vào cùng file SQLite với cache dịch, ở bảng riêng. `MemoryAnnotationStore` dùng cho test.
- API mỏng (`api/app.py`) chỉ kiểm tra dữ liệu rồi gọi store. Lắp phụ thuộc ở `cli.py` (composition root).
- Frontend: hook `useAnnotations` (cùng kiểu với `useTranslations`: một reducer, cập nhật lạc quan trước, lưu sau). Mỗi chú thích lưu ngay khi tạo hoặc sửa. Vị trí đọc lưu khi đổi trang, debounce 1 s.

**Quy tắc ở ranh giới tin cậy** (API là ranh giới, kể cả khi chạy local):
- `book_id` phải là sách đang mở; `page` trong `[0, page_count)`; mọi tọa độ trong `[0, 1]`; `kind` và `color` nằm trong danh sách cho phép; `note` ≤ 10.000 ký tự; `id` do client sinh (UUID) để lưu lại nhiều lần vẫn cho cùng kết quả.
- Sai thì trả 422, không lưu một phần.
- Ghi trong một transaction SQLite: tắt app giữa chừng không làm hỏng dữ liệu.

### R5 Xuất PDF có chú thích (backend)

- `POST /api/export` dùng PyMuPDF (`add_highlight_annot`, `add_text_annot`) ghi các chú thích đã lưu vào **một bản sao** rồi trả về để tải xuống. Mở bằng Evince, Okular hay Adobe vẫn thấy highlight và ghi chú.
- File gốc giữ nguyên: hash không đổi, cache parse và cache dịch còn nguyên.
- Làm ở backend vì PyMuPDF đã có sẵn và làm việc này tốt. Frontend không cần biết định dạng chú thích của PDF.

### R6 Kiểm thử
- **Backend:** test store (thêm, sửa, xóa, vị trí đọc), test API (422 khi dữ liệu sai, `book_id` lạ), test xuất PDF (mở bản xuất bằng PyMuPDF, đếm số chú thích, so hash file gốc trước và sau).
- **Frontend:** hàm đổi tọa độ (client rect sang tọa độ chuẩn hóa và ngược lại) là hàm thuần, có test đơn vị. Phần còn lại kiểm tra bằng tay theo checklist trong PR.

### Để sau v0.1-reader
- Bôi đen và ghi chú ở **panel tiếng Việt**: bản dịch là HTML do app sinh, đổi khi sửa glossary nên dễ lệch. Khi làm thì gắn theo `block_id` và `quote`.
- Đồng bộ chú thích với file PDF khi người dùng tự sửa file bằng app khác.

---

## v0.1.1: Đọc không cuốn chiếu (nhảy chương, đọc lướt)

**Trạng thái: đã làm S1.8, S1.9 bước 1, S1.10 phần parser; breadcrumb trong prompt bị loại sau A/B (2026-11-19).** S1.11 đã có nhờ v0.1-reader.

**Mục tiêu đo được:** người đọc nhảy từ trang bất kỳ sang trang bất kỳ (qua mục lục hoặc kéo thanh cuộn) thì thấy chữ tiếng Việt đầu tiên ở trang mới sau **< 2,5 s**, không phải chờ đoạn cũ dịch xong. Lướt 20 trang liền không đẩy đoạn thân bài nào vào worker.

**Use case.** Thiết kế v0.1 ngầm giả định người đọc đi tuần tự, 1,5–3 phút/trang (01 §4). Kỹ sư và nghiên cứu viên đọc sách chuyên khảo 300–800 trang thường không làm vậy:
- **Lướt (skim):** cuộn nhanh qua chương Introduction/History để nắm cấu trúc, ký hiệu, hình; chỉ cần tiêu đề, công thức và hình.
- **Nhảy (jump):** từ mục lục tới Chương 8, đọc 2 trang, quay về Chương 2 xem lại một định nghĩa trong 20 giây, rồi sang Chương 12.
- **Tra một đoạn:** đọc tiếng Anh là chính, chỉ cần dịch đúng một đoạn khó.

**Hiện trạng v0.1 với các use case này** (đối chiếu code, 2026-11-18):

| Vấn đề | Trạng thái |
|---|---|
| **Nghẽn đầu hàng:** `set_focus` chỉ đánh thức worker, không hủy đoạn đang dịch. Nhảy xa thì phải chờ đoạn cũ xong (15–18 s, lâu hơn nếu phải dịch lại). | **Lỗi chính, chưa sửa** |
| **Lướt tốn CPU:** debounce 150 ms nên mỗi lần khựng tay khi lướt đều kích hoạt dịch cả đoạn thân bài. | Chưa sửa |
| **Mất ngữ cảnh khi nhảy vào giữa sách:** không có đoạn trước cùng mạch; từ đa nghĩa ngoài seed (*potential*, *kernel*) dễ bị dịch sai nghĩa. | Chưa sửa |
| **Lệch vị trí trên sách nhiều khổ trang:** `PdfPane` lấy tỉ lệ của trang 1 cho mọi trang. | Chưa sửa |
| Khóa cache phụ thuộc cả đoạn trước | Đã sửa: chỉ còn câu cuối (S1.3) |
| QA thuật ngữ gây vòng dịch lại, đoạn `flagged` không vào cache | Đã sửa: lỗi cứng/mềm (S1.4) |
| Đoạn chưa dịch hiện thẻ thô hoặc ô trống | **Không có lỗi này:** đoạn `pending` đã hiện tiếng Anh gốc kèm KaTeX (`ReaderPane`) |

### Từng case và cách xử lý (đã làm, 2026-11-19)

Quy tắc chung: **vị trí đọc (focus) quyết định CPU dịch gì.** Cuộn tay thì focus chỉ gửi khi người đọc dừng đủ lâu; nhảy có chủ đích thì gửi ngay. Đoạn đang dịch mà rơi ra ngoài cửa sổ `[trang − 1, trang + 2]` của focus mới thì bị hủy và quay về hàng chờ.

| Case | Người đọc làm gì | Cách xử lý | Ở đâu |
|---|---|---|---|
| **UC1** Nhảy bằng mục lục | Bấm một mục ở thanh bên | Nhảy có chủ đích: gửi focus ngay; scheduler hủy đoạn đang dịch ở xa, dịch trang mới trước | `PdfViewer` (`scrollPageIntoView` → `onNavigate(explicit)`), `App.onNavigate`, `ReadingScheduler.set_focus` |
| **UC2** Gõ số trang (Ctrl+L), bấm link, kết quả tìm | Nhập trang 50, bấm "Figure 6.2", Enter trong ô tìm | Như UC1 | như trên |
| **UC3** Quay lại (Alt+←/→) | Quay về chỗ vừa nhảy đi | Như UC1 (bắt `popstate`) | `PdfViewer` |
| **UC4** Lướt nhanh panel PDF | Lăn chuột liên tục qua nhiều trang | Panel PDF dẫn, bản dịch đi theo; focus chỉ gửi khi dừng ≥ 600 ms; khi gửi, đoạn đang dịch ở xa bị hủy | `useReadingFocus` (`FOCUS_DEBOUNCE_MS`), `set_focus` |
| **UC5** Đọc tiếp sang trang kế | Cuộn chậm qua ranh giới trang | Đoạn đang dịch vẫn trong cửa sổ mới nên **không** bị hủy | `set_focus` |
| **UC6** Lướt nhanh panel dịch | Lăn chuột trên bản dịch | Như UC4, panel dịch dẫn | `ReaderPane`, `useReadingFocus` |
| **UC7** Nhảy vào giữa một mục khác | Bất kỳ cách nhảy nào ở trên | Câu cuối của đoạn trước chỉ làm ngữ cảnh khi **cùng mục** (`Block.section`); đoạn đầu mục mới không mang chủ đề cũ vào prompt | `pdf_parser._assign_sections`, `ReadingScheduler._previous` |

**Đo** (trình duyệt thật, backend giả chậm như Qwen3-4B trên CPU: chữ đầu 1,9 s, ~12 từ/s; chi tiết và cách chạy lại ở [`experiments/nonlinear/`](../experiments/nonlinear/RESULTS.md)):

| Case | Trước (v0.1) | Sau |
|---|---|---|
| UC1 chữ đầu ở trang đích | 13,8 s | **2,0 s** |
| UC2 | 9,2 s | **2,0 s** |
| UC3 | 5,1 s | **2,0 s** |
| UC4 chữ đầu ở chỗ dừng lướt | 9,3 s | **2,2 s** |
| UC4 số lần gửi focus khi lướt 30 trang | 12 | **1** |
| UC5 số đoạn bị hủy | 0 | **0** |
| UC6 chữ đầu ở chỗ dừng lướt | 2,4 s | 2,5 s (không đổi) |

Mục tiêu < 2,5 s đạt: thời gian còn lại gần bằng thời gian ra token đầu của chính model.

**Test tự động:** `tests/test_pipeline.py` (nhảy xa thì hủy và dịch trang mới trước; nhảy gần thì không hủy; ngữ cảnh chỉ trong cùng mục), `tests/test_pdf_parser.py` (gán mục theo TOC, theo số mục khi TOC rút gọn tên, theo heading khi không có TOC).

### S1.8 Hủy đoạn đang dịch khi người đọc nhảy xa

**Phương pháp** (`core/scheduler.py`)
- Trong `set_focus`, nếu đoạn đang chạy nằm **ngoài cửa sổ mới** `[trang − 1, trang + prefetch]` thì `cancel()` task của nó và trả đoạn về `pending`. Cơ chế đã có sẵn cho `requeue` (sửa glossary): hủy task asyncio sẽ đóng stream HTTP, và `llama-server` dừng giải mã khi client ngắt kết nối.
- Đoạn trong cửa sổ mới (nhảy gần) thì để chạy tiếp.
- **(Tinh chỉnh sau, nếu đo thấy cần)** Giữ lại đoạn đã sinh ≥ 80% độ dài ước tính (độ dài nguồn × 1,28) để lưu cache thay vì bỏ.

**Đã loại:** tăng số worker. Trên CPU một request llama.cpp đã dùng hết băng thông bộ nhớ (S1.6), nên chạy song song không làm nhanh hơn.

**Rủi ro:** chưa kiểm chứng `llama-server` dừng giải mã ngay khi client ngắt ở mọi phiên bản. **Đo:** thời gian từ lúc ngắt đến khi CPU rảnh; TTFP sau khi nhảy trong lúc đang dịch.

**Kết quả (2026-11-19):** đã kiểm chứng ([`experiments/cancel/`](../experiments/cancel/RESULTS.md)). Ngắt stream thì request kế tiếp được nhận sau 0,16 s, so với 34,9 s nếu không ngắt. Quy tắc giữ lại đoạn đã sinh ≥ 80% chưa làm: chưa thấy cần.

### S1.9 Phân biệt lướt và đọc ở client

**Phương pháp** (`web/src/hooks/useReadingFocus.ts`)
- **Bước 1 (rẻ, đã làm):** debounce 600 ms cho cuộn tay; nhảy có chủ đích (mục lục, số trang, link, tìm, Alt+←/→) gửi focus ngay. Lướt 30 trang chỉ gửi 1 focus thay vì 12.
- **Bước 2 (khi cần):** gửi kèm ý định `POST /api/focus {index, intent}`:
  - `skim` (đang cuộn nhanh, hoặc dừng < 600 ms): backend chỉ dịch các heading trên trang.
  - `read` (dừng ≥ 600 ms): dịch đoạn thân bài tại vị trí đọc như hiện tại.
  - `jump` (bấm mục lục, bấm vào một đoạn): gửi ngay, không chờ debounce, ưu tiên cao nhất. Đây là "chạm để dịch" của S2.2, kéo lên sớm vì không cần extension.
- Đoạn chưa dịch vẫn hiện tiếng Anh gốc kèm KaTeX như hiện tại. Có thể làm chữ xám nhạt để phân biệt với bản dịch.

**Căn cứ:** hành vi lướt và nhảy trong use case ở trên. Ngưỡng 600 ms là ước đoán, cần chỉnh theo log thực tế.

**Đo:** số đoạn thân bài được dịch nhưng không bao giờ được xem (thời gian xem < 1 s) trong một phiên giả lập lướt 20 trang.

### S1.10 Ngữ cảnh từ mục lục (TOC breadcrumb)

**Phương pháp** (`adapters/pdf_parser.py`, `core/pipeline.py`)
- Khi parse, đọc mục lục (`doc.get_toc()`) và gán cho mỗi block đường dẫn mục chứa nó, ví dụ `Deep Learning > Ch.6 Deep Feedforward Networks > 6.5 Back-Propagation` (khoảng 20 token).
- Đưa breadcrumb vào prompt ("Section: …", chỉ làm ngữ cảnh) và vào khóa cache.
- Câu cuối của đoạn trước chỉ dùng khi cùng mục.
- Sách không có mục lục nhúng thì dùng heading gần nhất phía trên do parser đã tìm được.

**Căn cứ:** SubDocTrans: tri thức cấp chủ đề giúp dịch cấp tài liệu. Breadcrumb thay được một phần "tóm tắt chương" của S3.3 mà không phụ thuộc lịch sử đọc, nên dùng được ngay cả khi nhảy vào trang 450 từ giây đầu.

**Rủi ro:** đổi khóa cache làm mất hiệu lực cache cũ một lần (tăng `PROMPT_VERSION`). **Đo:** độ chính xác từ đa nghĩa trên các mục chứa từ đa nghĩa của bộ benchmark, khi có và khi không có breadcrumb.

**Trạng thái (2026-11-19):** phần parser đã làm. `Block.section` được gán theo mục lục: khớp heading theo tên, nếu TOC rút gọn tên thì khớp theo số mục, không khớp thì tính từ đầu trang; sách không có TOC thì dùng heading gần nhất. Câu ngữ cảnh chỉ dùng khi cùng mục (UC7). **Breadcrumb trong prompt: không đưa vào** ([A/B](../experiments/breadcrumb/RESULTS.md), Qwen3-4B, 78 mục đa nghĩa): chrF++ 66,6 → 66,8, chênh lệch theo từng mục +0,28 (khoảng tin cậy 95% [−0,33; +0,94], tức không khác biệt), trong khi TTFT tăng 1,77 → 1,95 s và cache dịch mất hết. Đo lại khi có bộ từ đa nghĩa duyệt tay, hoặc với sách ngoài ML.

### S1.11 Kích thước thật từng trang

**Đã gộp vào v0.1-reader R1:** `PDFViewer` của pdf.js tự dùng kích thước từng trang. Mục này chỉ còn lại nếu không làm v0.1-reader.

**Phương pháp (cũ):** API trả `page_sizes` (PyMuPDF đọc tức thì, không cần parse); `PdfPane` dùng kích thước từng trang thay cho tỉ lệ trang 1. Giúp nhảy xa đúng vị trí và đồng bộ hai panel đúng trên sách có trang khổ ngang.

### Để sau v0.1.1 (chỉ làm khi đo thấy cần)

| Ý tưởng | Vì sao chưa làm |
|---|---|
| **Parse lười theo trang**, định danh block bằng `(page, seq)` thay cho chỉ mục phẳng | Phải viết lại IR, API, scheduler và frontend. Parse cả sách chỉ chậm ở lần mở đầu (~18 s cho 800 trang ước tính) vì có cache; trước mắt hiện thanh tiến độ là đủ |
| ~~**Ảo hóa DOM theo trang**~~ | Đã làm ở v0.1.2 (đo thấy 188k node DOM trên sách 548 trang) |
| **Khóa neo cuộn** khi đoạn phía trên dài ra lúc stream | Cần khi người đọc thấy nhảy dòng; chưa có báo cáo |
| **Hàng đợi 3 tầng**, gom 2–4 heading vào một request | Thay thế dần bằng `intent` của S1.9 nếu đo thấy hàng đợi còn nghẽn |
| **Model nhẹ hơn** (Qwen3-1.7B, speculative decoding với 0.6B) cho máy 8 GB | Trái với kết quả S0.2 về chất lượng; chỉ làm thành tùy chọn cấu hình, không đổi mặc định |

---

## v0.1.2: Sách thật, lớn và nặng (RLbook2020, 548 trang, 73 MB)

Kiểm trên sách thật với Qwen3-4B, CPU i5-11400H, máy 16 GB đang bật nhiều ứng dụng khác. Coi đây là tài liệu chuẩn khi người dùng mở app.

**Trạng thái: đã làm (2026-11-19).** Kịch bản kiểm: `experiments/ui/realbook.mjs`, `uc8_point.mjs`, `memory.mjs`, `ui_check.mjs`.

### UC8: Lướt tới trang rồi đọc đoạn cuối (hoặc đoạn cần) trước

| | |
|---|---|
| Người đọc | Lướt tới một trang, kéo xuống, đọc ngay đoạn cuối hoặc đoạn mình cần, không đọc từ trên xuống |
| Trước | Vị trí đọc là khối ở đầu khung nhìn, nên các đoạn phía trên được dịch trước. Đoạn cần đọc phải chờ **4–98 s** (3 trang × 2 lần đo) |
| Xử lý | Con trỏ dừng 400 ms trên một khối chưa dịch, ở PDF hoặc bản dịch, gửi `POST /api/focus {index, pin: true}`. Scheduler hủy khối đang chạy (khác khối được trỏ) và dịch khối được trỏ ngay |
| Sau | **1,4–3,7 s**, không khối nào phía trên được dịch trước nó |
| Code | `ReadingScheduler.set_focus(index, pin)`, `App.tsx` (`POINT_DWELL_MS`), test `test_pointing_at_a_paragraph_translates_it_next_even_inside_the_window` |

### Lỗi render tìm thấy trên sách thật

| Lỗi | Nguyên nhân | Cách sửa |
|---|---|---|
| θ → ✓, π → ⇡, α → ↵, ∈ → 2, "different" → "di↵erent" | PDF do TeX trên Mac sinh ra có `ToUnicode` sai, còn tên glyph trong `/Differences` thì đúng | `_glyph_fixes`: với font có cả hai, dựng lại ký tự từ tên glyph (bảng TeX OML/OMS/CMEX, chữ ghép). Không bao giờ đổi dấu cách (CMSY ánh xạ `arrowleft` thành dấu cách) |
| Mã giả bị dịch như văn xuôi, các dòng dồn thành câu | Parser coi khung Algorithm là đoạn văn | `_algorithms`: khung (kể cả khung bo góc có tô màu) chứa `Input:`/`Loop …:`, hoặc tiêu đề `Algorithm N.M` giữa các đường kẻ, thành một khối ảnh, không dịch. PDF không có đường kẻ dạng vector (Goodfellow bản HTML): thân thuật toán kéo tới khoảng trống > 14 pt đầu tiên. Bỏ qua hình chữ nhật nền > ½ trang |
| PDF một sách, bản dịch sách khác | URL `/api/book/pdf` giống nhau cho mọi sách, trình duyệt cache theo heuristic; ảnh khối cache 1 ngày với id `p342b1` trùng giữa các sách | `Cache-Control: no-cache` cho PDF và ảnh khối |
| Hình ngay dưới khung thuật toán bị cắt lẹm vào khung | Vùng hình tính trước khi biết có khung | Đẩy mép trên của hình xuống dưới khung |
| Alt+← sau khi gõ số trang không quay lại | Nhảy bằng số trang không ghi lịch sử | `linkService.goToPage` (có `pushPage`) |
| Tìm kiếm trông như hỏng | 548 trang: kết quả đầu sau 10–20 s, ô kết quả để trống | Hiện "Đang tìm…" |

### RAM (máy 16 GB, người dùng bật nhiều ứng dụng)

| Thành phần | Trước | Sau | Cách làm |
|---|---|---|---|
| llama-server (RSS ẩn danh) | 2.362 MB | **679–830 MB** | `--no-repack`: trọng số nằm trong page cache của file model, kernel thu hồi được khi thiếu RAM, thay vì một bản sao riêng 1,7 GB. Tốc độ không đổi (TTFT 2,0 s / 2,6 s; dịch xong đoạn 13,0 s / 13,6 s) |
| Tab đọc (Chrome, tổng) | 2.010 MB, 188.718 node DOM, 5.063 công thức KaTeX | **1.738 MB**, 12.709 node, 28 KaTeX | Panel dịch chỉ render ±3 trang quanh chỗ đọc; các khối khác là khung rỗng ước lượng chiều cao, `overflow-anchor` giữ chỗ đọc khi khung được thay |
| Server app | ảnh crop giữ mãi | ≤ 64 ảnh | `lru_cache` |

Đã thử, không dùng: KV cache q8 + flash-attention (−270…−420 MB nhưng chậm 7–23%); `--cache-ram 0` (RSS gần như không đổi).
Còn lại của tab: renderer ~970 MB (gồm worker pdf.js giữ file 73 MB), phần còn lại là Chrome cố định (~900 MB, trình duyệt thật của người dùng vốn đã tốn).

### Tốc độ mở sách

- Lần đầu mở RLbook2020: **24 s** parse (sau đó có cache, 1 s). Sửa một chỗ O(n²) trong `_lines` (không đổi kết quả). Chia `_chars` cho 6 tiến trình chỉ nhanh 1,6× vì pickle, nên không làm.
- **Việc tiếp theo:** cho đọc PDF ngay, parse chạy nền và báo tiến độ trong panel dịch; parse trang đang đọc trước.

### Đọc nhanh hơn: giới hạn là tốc độ sinh chữ, nên dịch trước

Đo trên đoạn 67 từ (Qwen3-4B, CPU, lần chạy đầu, không cache):

| Cấu hình | Dịch xong đoạn |
|---|---|
| Qwen3-4B (mặc định) | 13,0 s |
| + speculative n-gram (`ngram-simple` / `ngram-cache`) | 13,2 / 15,4 s |
| + Qwen3-1.7B làm model nháp | 13,3 s |
| Chỉ Qwen3-1.7B (`--reasoning-budget 0`) | 10,9 s, chất lượng thấp hơn (S0.2) |

Không có cách tăng tốc miễn phí trên CPU này (~13 token/s). Nên:
- **Bỏ các khối không cần dịch:** tiêu đề trang cỡ chữ thường có số trang tách xa ("104   Chapter 5: …") giờ là furniture. RLbook2020: 6.622 → 6.005 khối (−9% lượt dịch).
- **UC9 Dịch trước chương:** nút "Dịch trước chương" ở thanh trên. Chương là cấp mục lục lớn nhất trải dài ≤ 80 trang (cấp đầu của sách RL là *Phần*). Khi cửa sổ đọc đã dịch xong, scheduler dịch tiếp chương đó theo thứ tự (`POST /api/ahead {first, last}`, `ReadingScheduler.set_ahead`). Việc dịch trước chỉ nhường CPU khi trang người đọc đang xem còn đoạn chờ dịch. Đo thực tế: một chương 126 đoạn cần ~27 phút, nên bật trước khi đọc hoặc để chạy khi đọc chậm.
- **Lâu dài:** distill hoặc fine-tune một model nhỏ (1.7B) về chất lượng của 4B (S4.x), hoặc dùng endpoint OpenAI-compatible từ xa (đã hỗ trợ qua `SCHOLARFLOW_LLM_BASE_URL`, đánh đổi quyền riêng tư).
- Lưu ý `--no-repack`: lần dịch đầu sau khi bật server, TTFT ~20 s vì model được đọc từ đĩa vào page cache.

UI: đoạn chưa dịch có nhãn "Chờ dịch" / "Đang dịch…" ở lề trái (dưới 1200 px thì nằm trên đoạn).

### Để sau v0.1.2
| Ý tưởng | Vì sao chưa làm |
|---|---|
| Tắt llama-server khi rảnh N phút, bật lại khi cần (~2 s từ page cache) | Giải phóng ~0,7 GB lúc không đọc; cần translator tự khởi động lại server |
| `∇\J` (dấu `\widehat` của CMEX còn sót), số mũ chú thích lọt vào chữ ("th₁e") | Ít gặp; sửa khi có bộ kiểm render theo trang |
| Ở 1100 px, thanh công cụ PDF xuống 2 dòng và trang PDF ở 110% bị cắt ngang | Cần chọn lại bố cục thanh công cụ cho màn hẹp |
| Kiểm "rê chuột PDF → đánh dấu bản dịch" fail 1 lần, không tái hiện được trên trang 50, 314, 315, 343 | Theo dõi; có thể do khối đích còn là khung rỗng ngay sau khi nhảy |

---

## v0.2: Chrome extension và "chạm để dịch"

### S2.1 Chặn link PDF

**Phương pháp** (theo mẫu extension MV3 của pdf.js)
- Quy tắc `declarativeNetRequest` khớp header phản hồi `Content-Type: application/pdf` (cần Chrome ≥ 128; bản 123–127 bỏ qua điều kiện này một cách âm thầm, nên phải kiểm tra phiên bản).
- `webNavigation.onBeforeNavigate` cho `file://`. Người dùng phải tự bật "Allow access to file URLs".
- Không chuyển hướng PDF tải bằng POST.
- Extension tải nội dung PDF bằng cookie của người dùng rồi gửi sang `localhost` (cho PDF cần đăng nhập), sau đó mở reader local.
- Xin quyền host dưới dạng *tùy chọn* để tránh bị review sâu vì `<all_urls>`.

**Đã loại:** dùng `tabs.onUpdated` làm cơ chế chính, vì nó chạy quá muộn và trình xem PDF mặc định sẽ lóe lên trước.

**Rủi ro:** URL ký một lần và một số trường hợp cookie SameSite. Khi đó chuyển sang nút "mở bằng ScholarFlow" thủ công.

### S2.2 Chạm để dịch

**Phương pháp:** ở chế độ đọc tiếng Anh, chạm một đoạn sẽ đẩy đoạn đó lên đầu hàng đợi với ưu tiên tức thì (vượt qua cửa sổ), và chỉ dịch đoạn đó. Không dịch trước.

**Căn cứ:** người đọc khá tiếng Anh chỉ cần trợ giúp ở đoạn khó; chi phí CPU gần bằng 0 khi không chạm.

### S2.3 Bản nháp / bản tinh (chỉ khi v0.0 cho thấy cần)

**Phương pháp:** opus-mt-en-vi (CTranslate2 int8) cho bản nháp gần như tức thì. LLM thay bản tinh vào **những đoạn đang không nằm trên màn hình**; đoạn đang được đọc giữ nguyên bản nháp cho tới khi người đọc cuộn đi.

**Căn cứ:** benchmark chính thức của CTranslate2 đạt hàng nghìn token/giây cho model cỡ Transformer-base trên GPU, và vẫn nhanh trên CPU với int8 (cần đo). Chất lượng NMT nhỏ thấp (WMT25), nên nó chỉ được làm bản nháp.

**Rủi ro:** chữ thay đổi dưới mắt người đọc. Đã giảm thiểu bằng luật chỉ thay ngoài màn hình.

---

## v0.3: EPUB, arXiv và nhất quán cả sách

### S3.1 EPUB / HTML đầu vào
**Phương pháp:**
- Đoạn văn lấy thẳng từ XHTML (`<p>`, `<h*>`), không cần dò bố cục.
- `<math>` (MathML) và `<code>` thành span được bảo vệ.
- Ảnh giữ nguyên.

**Căn cứ:** bilingual_book_maker xử lý EPUB tốt; lỗi của nó chỉ nằm ở đường PDF (FINDINGS). Đường EPUB loại bỏ hẳn P1/P2 ở khâu parse.

### S3.2 Đường tắt nguồn LaTeX của arXiv
**Phương pháp:** nếu PDF có arXiv ID, tải e-print, chuyển sang cấu trúc bằng pandoc hoặc LaTeXML để có LaTeX chính xác cho mọi công thức.

**Căn cứ:** khoảng 90% bài trên arXiv có nguồn LaTeX (nguồn thứ cấp, chưa kiểm chứng). Đây là đường "không lỗi công thức" mạnh nhất (notes Q4).

**Rủi ro:** macro tùy biến; căn vị trí nguồn với PDF cho đồng bộ 2 panel; license của từng bài.

### S3.3 Nhất quán cấp sách
**Phương pháp:**
- **Tóm tắt chương** (2–3 câu, tạo khi người đọc vào chương) được thêm vào ngữ cảnh mỗi đoạn. Bổ sung cho breadcrumb mục lục của S1.10, vốn có ngay cả khi người đọc chưa đi qua chương.
- **Glossary từ Index:** trích trang Index cuối sách (mẫu `term, 123, 456`) thành thuật ngữ "chưa duyệt". Đối chiếu với seed, và gợi ý người dùng duyệt các thuật ngữ xuất hiện nhiều.

**Căn cứ:**
- SubDocTrans: tri thức cấp chủ đề/tài liệu cải thiện dịch cấp tài liệu.
- BabelDOC (ACL 2026 demo): trích thuật ngữ và ngữ cảnh xuyên trang.
- WMT25: độ nhất quán cấp tài liệu là điểm yếu còn lại.

**Đo:** độ nhất quán thuật ngữ trên cả một chương ("most frequent" pseudo-reference như WMT25).

---

## v1+: Model riêng, glossary tự mở rộng, sách scan, TTS

### S4.1 Chưng cất model 1,5–4B chuyên EN→VI kỹ thuật

**Phương pháp**
1. **Dữ liệu:** các đoạn *đã qua kiểm lỗi* mà app sinh ra (gồm glossary, thẻ, bản dịch). Chọn lọc kiểu MT-PATCHER: ưu tiên các đoạn student làm sai so với teacher.
2. **SFT:** loss tăng trọng số ở các vị trí thẻ `<mK/>` (ý tưởng tag-preservation của thiết kế gốc), cộng định dạng glossary trong input.
3. **Preference optimization:** cặp (bản người dùng đã sửa glossary làm bản thắng, bản cũ làm bản thua), theo Berger et al. (EMNLP 2025 Industry). Sửa đổi của người dùng chính là post-edit.
4. **(Tùy chọn)** Reward thuật ngữ bằng word alignment, như công thức huấn luyện của Hunyuan-MT.
5. **Xuất GGUF:** so với teacher trên bộ S0.1.

**Căn cứ**
- **Myung et al.:** student tốt nhất là LLM 7–9B fine-tune (Wterms 0.974); NLLB-600M kém nhất (0.685). Vì vậy student nên là **decoder 1,5–4B**, không phải Seq2Seq 250M.
- **DuTerm** (NLLB-3.3B) vẫn cần LLM hậu biên tập; **Lingua Custodia** (4B + GRPO) chỉ đạt 70%. Đây là rủi ro chất lượng, phải có cổng đo.
- **Attieh et al. (EMNLP 2026):** điểm hòa vốn của chưng cất phụ thuộc lưu lượng phục vụ. Với dự án này lý do là **chạy CPU offline**, không phải tiết kiệm tiền.

**Cổng quyết định:** chỉ phát hành khi student ≥ model mặc định của v0.0 về chất lượng *và* nhanh hơn rõ rệt trên CPU.

### S4.2 Glossary tự mở rộng (thuật ngữ ngoài seed)

**Bài toán:** seed glossary chỉ phủ Toán/ML/CS. Mở sách ngành khác (hệ phân tán, kinh tế lượng, y sinh) thì thuật ngữ cốt lõi không có trong glossary. Nhưng tự trích không kiểm duyệt chính là nguyên nhân lỗi P3 của pdf2zh (78 mục sai, nhân ra cả cuốn). Nguyên tắc: **thuật ngữ tự trích không bao giờ được áp cứng khi chưa qua cổng kiểm duyệt, và không chạy trên đường găng TTFP.**

**Phương pháp** (theo thứ tự làm, mỗi bước có cổng đo riêng):
1. **Trích ứng viên bằng thống kê, không dùng LLM.** Cụm 1–4 từ chưa có trong glossary, lấy từ ba nguồn: chữ in nghiêng/đậm ở lần định nghĩa đầu (không tính biến toán, xem S1.1), heading, trang Index (S3.3). Xếp hạng bằng C-Value có trọng số bố cục, để cụm dài như *regularization term* không bị cắt thành *term*. Từ đơn đa nghĩa (*term*, *field*, *kernel*, *potential*, *ring*, *chain*…) chỉ được đề xuất trong cụm ghép. Tối đa 25 ứng viên/chương, mỗi ứng viên kèm tối đa 2 câu ngữ cảnh.
2. **Gợi ý cho người duyệt.** Ứng viên hiện trong `GlossaryPanel` ở chế độ `KEEP_EN` (giữ tiếng Anh trong bản dịch), kèm bản dịch gợi ý; người đọc duyệt một chạm. Bước này đã an toàn vì không có gì được áp tự động.
3. **(Thử nghiệm) Cổng tự duyệt bằng độ tin cậy.** Gọi `llama-server` ở chế độ không stream, `temperature = 0`, có `logprobs`, dịch ứng viên trong 2 câu ngữ cảnh độc lập. Tính xác suất trung bình hình học, entropy chuẩn hóa trên top-5, và độ giống nhau giữa 2 bản dịch. Chỉ ứng viên vượt cả ba ngưỡng mới được áp tự động, ở chế độ `PARENTHETICAL` (luôn kèm từ gốc trong ngoặc ở lần đầu). Ứng viên có ký tự ngoài bảng chữ Latin/Việt bị loại.
4. **Áp xuôi chiều:** thuật ngữ tự duyệt chỉ áp cho các đoạn **chưa dịch**; không reset đoạn đã hiện trên màn hình, trừ khi người đọc tự sửa.
5. **Chỉ chạy khi rảnh:** worker chỉ kiểm duyệt khi không còn đoạn nào cần dịch trong cửa sổ đọc.

**Căn cứ:** FINDINGS (P3 của pdf2zh); C-Value (Frantzi et al. 2000) cho trích cụm thuật ngữ nhiều từ; self-consistency và entropy làm tín hiệu bất định.

**Rủi ro:**
- Logprob của model 4B lượng tử hóa không được hiệu chỉnh tốt. Các ngưỡng (ví dụ xác suất ≥ 0,82, entropy ≤ 0,25, độ giống ≥ 0,90) hiện là ước đoán, **phải hiệu chỉnh trên tập có nhãn trước khi bật bước 3**.
- Ánh xạ token về chuỗi JSON phải xử lý ký tự escape (`\"`, `\uXXXX`), nếu không sẽ lấy sai token.

**Cổng quyết định:** bật tự duyệt (bước 3) chỉ khi ≥ 95% thuật ngữ được tự duyệt là đúng nghĩa chuyên ngành, kiểm tay trên 3 chương thuộc 3 lĩnh vực ngoài ML (hệ điều hành, xác suất thống kê, kinh tế học), và 0 lần reset đoạn đang hiển thị do tiến trình ngầm.

### S4.3 Thích ứng trong lúc đọc (bộ nhớ dịch và QA mờ)

**Phương pháp**
- **QA thuật ngữ mờ:** thay so khớp chuỗi con chính xác bằng `rapidfuzz.fuzz.partial_ratio` trên chuỗi đã chuẩn hóa NFC: ≥ 90% là khớp, 75–90% là biến thể chấp nhận được (lỗi mềm, chỉ cảnh báo), < 75% là thiếu thuật ngữ. Rẻ (< 5 ms/đoạn), có thể làm sớm hơn v1 nếu số đoạn bị cảnh báo nhầm còn nhiều.
- **Bộ nhớ dịch trong sách:** đánh chỉ mục các đoạn đã qua QA hoặc đã được người đọc sửa bằng SQLite FTS5 ngay trong `SqliteCache`. Khi dịch đoạn mới, lấy tối đa 1 cặp (EN, VI) gần nhất theo BM25 trong cùng cuốn sách làm ví dụ ở cuối prompt, để giữ văn phong và cách dịch thuật ngữ xuyên chương.

**Rủi ro:** ví dụ trong prompt làm prompt dài thêm, tăng TTFT trên CPU. **Đo:** độ nhất quán thuật ngữ cấp chương (S3.3) và TTFT, khi có và khi không có ví dụ.

### S4.4 Dữ liệu cho chưng cất từ dấu vết sử dụng

Bổ sung cho S4.1. Ghi cặp `(nguồn, glossary, bản thắng, bản thua)` vào bảng `preference_traces` từ hai nguồn có sẵn:
- **Người đọc sửa thuật ngữ:** bản cũ là bản thua, bản dịch lại sau khi áp thuật ngữ mới và qua QA là bản thắng (Berger et al. 2025).
- **Tự sửa lỗi:** lượt đầu mất thẻ hoặc lệch thuật ngữ là bản thua, lượt dịch lại kèm phản hồi qua QA là bản thắng.

**Rủi ro:** dữ liệu từ một người dùng quá ít cho DPO (500–1.000 cặp mỗi nhóm ngành là mức tối thiểu ước tính). Student phải là model cùng họ với model mặc định của S0.2, hoặc phải qua lại cổng đo của S4.1. Chỉ ghi dữ liệu khi người dùng đồng ý; dữ liệu ở lại máy.

### S4.5 Sách scan và PDF khó
**Phương pháp:** với trang có độ tin cậy thấp (không có lớp text, hoặc cụm CID), chạy bất đồng bộ một VLM parser (PaddleOCR-VL, Apache-2.0, OmniDocBench 96.34) và cache theo hash. UniMERNet-tiny (Apache-2.0) theo yêu cầu cho nút "chép LaTeX".

**Rủi ro:** rất chậm trên CPU. Chỉ chạy cho trang khó, và báo trước cho người dùng.

### S4.6 Đọc audio, trợ lý hỏi đáp
- **TTS:** VieNeu-TTS v3 Turbo (song ngữ Anh–Việt; cần xác nhận license weights). Đọc công thức tiếng Việt bắt đầu từ dự án `vietmath-tts`.
- **Hỏi đáp / giải thích công thức:** Qwen3-4B trở lên hoặc endpoint tùy chọn. Qwen3-1.7B yếu cả với toán tiếng Việt tiểu học (arXiv 2604.17794). Mọi câu trả lời phải dẫn về block nguồn.

---

## Phụ lục: bản đồ paper → quyết định

| Paper / nguồn | Quyết định trong dự án | Phiên bản |
|---|---|---|
| Tu et al. 2016; HalOmi 2023; Guerreiro et al. 2023 | Không tin "0% bỏ sót"; bắt buộc có kiểm lỗi + dịch lại | v0.1 S1.4 |
| WMT25 General (EN→VI) | LLM thay NMT nhỏ; ứng viên 7B chuyên dịch | v0.0 |
| WMT25 Terminology | Glossary trong prompt; đo term accuracy + Random-Term + nhất quán | v0.0, v0.1 S1.3 |
| Myung et al. 2024 | Ba chế độ thuật ngữ, Wterms; student 1,5–4B | v0.1 S1.5, v1 S4.1 |
| Hanneman & Dinu 2020 | Đặt thẻ là hành vi học được → kiểm multiset thẻ | v0.1 S1.4 |
| Dinu et al. 2019; Hokamp & Liu 2017; Post & Vilar 2018 | Không dùng constrained decoding cứng | — |
| PDFMathTranslate (pdf2zh `vflag`) | Tín hiệu font/Unicode/chỉ số/ngoặc; bỏ `.*Ital` | v0.1 S1.1 |
| BabelDOC (ACL 2026 demo) | Cho ghi đè regex theo sách; ngữ cảnh xuyên trang; lỗi qua trang là việc dự án tự giải | v0.1 S1.1–S1.2, v0.3 |
| SubDocTrans (Findings EMNLP 2025) | Ngữ cảnh = thuật ngữ + đoạn trước (+ tóm tắt chương) | v0.1 S1.3, v0.3 |
| OmniDocBench; CDM (CVPR 2025) | Metric cho parser; CDM chỉ cho inline | v0.0, v0.1 |
| pdf.js MV3 extension | DNR theo header phản hồi + webNavigation | v0.2 |
| MT-PATCHER; Berger et al. 2025; Hunyuan-MT report | Chưng cất chọn lọc; preference optimization trên sửa đổi người dùng; reward thuật ngữ | v1 |
| Attieh et al. 2026 | Chưng cất vì offline/CPU, có cổng chất lượng | v1 |
| Frantzi et al. 2000 (C-Value) | Trích ứng viên thuật ngữ nhiều từ, không cắt vụn cụm dài | v1 S4.2 |
| SubDocTrans (lại) | Breadcrumb mục lục làm ngữ cảnh khi nhảy chương | v0.1.1 S1.10 |
| PaddleOCR-VL; UniMERNet | Sách scan; "chép LaTeX" | v1 |
