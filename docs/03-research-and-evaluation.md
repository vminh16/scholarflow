# ScholarFlow: Nghiên cứu & Đánh giá

*Cập nhật 2026-11-16 · Bộ tài liệu: [01 Sản phẩm](01-product.md) · [02 Kiến trúc](02-architecture.md) · **03 Nghiên cứu & đánh giá** · [04 Giải pháp](04-solution.md)*

> Tài liệu này hợp nhất ba nguồn:
> - giải pháp AI gốc (cơ sở khoa học, engine, đánh giá);
> - nhận xét sơ bộ;
> - báo cáo audit có kiểm chứng nguồn.
>
> Bằng chứng đầy đủ, URL nguồn và 15 chỗ sửa overclaim nằm ở [`research/Audit giải pháp ScholarFlow AI.md`](research/Audit%20giải%20pháp%20ScholarFlow%20AI.md) và [`research/notes/`](research/notes/). Thí nghiệm thực tế nằm ở [`experiments/tool-eval/FINDINGS.md`](../experiments/tool-eval/FINDINGS.md).

---

## 1. Tóm tắt

- **Pain point là thật:** đã tái hiện trên sách Goodfellow với 2 tool mạnh nhất hiện có ([01 §3](01-product.md#3-pain-point-đã-kiểm-chứng-bằng-thí-nghiệm)).
- **Hướng engine gốc bị bác bỏ:** "Seq2Seq NMT nhỏ vì 0% bỏ sót" không đúng. Bằng chứng WMT25 nghiêng về LLM có glossary trong prompt (§3).
- **Hướng mới:** LLM nhỏ chạy local trên CPU, bù chất lượng bằng pipeline (glossary có kiểm duyệt, thẻ bảo vệ, kiểm lỗi rồi dịch lại) và bù độ trễ bằng dịch theo vị trí đọc. **Model đã chốt sau benchmark CPU: Qwen3-4B-Instruct-2507** (§3.3, [kết quả](../benchmark/results/cpu/README.md)).

## 2. Cơ sở nghiên cứu đã kiểm chứng

Tám công trình được trích dẫn trong thiết kế gốc đều có thật. Bảng dưới ghi thông tin đã sửa theo audit và cách dự án dùng chúng *hiện nay*.

| Công trình | Thông tin đúng | Kết luận thực tế | Dự án dùng thế nào |
|---|---|---|---|
| **PDFMathTranslate** (Ouyang et al.) | EMNLP 2025 System Demos, pp. 918–924. AGPL-3.0 | Tool mã nguồn mở: nhận diện bố cục, dịch qua dịch vụ cắm được, render lại PDF giữ layout. Là bài demo, không "chứng minh" gì | Đối chứng thí nghiệm (P1, P2, P3). Học cách thay công thức bằng placeholder, nhưng **không** dịch đè lên PDF |
| **Parenthetical Terminology Translation** (Myung et al.) | WMT 2024, pp. 1410–1427 | Anh→**Hàn**. Fine-tune tốt hơn hẳn 1-shot prompting; **tốt nhất là LLM 8B fine-tune**, NLLB-600M fine-tune kém nhất (0.685 term accuracy) | Chế độ `PARENTHETICAL`; metric Wterms. **Không** phải bằng chứng để chọn Seq2Seq |
| **MT-PATCHER** (Li et al.) | NAACL 2024, pp. 6445–6459 | Chưng cất chọn lọc từ LLM sang model dịch nhỏ | Hướng tương lai (§5.1) |
| **Preference Optimization on Post-Edits** (Berger et al.) | EMNLP 2025 Industry, pp. 607–617 (Anh–Đức) | Tăng đáng kể độ chính xác thuật ngữ đa nghĩa, không "giải quyết triệt để" | Hướng tương lai: các chỉnh sửa glossary của người dùng chính là post-edit (§5.1) |
| **SubDocTrans** (Hong et al.) | Findings EMNLP 2025, pp. 14490–14506 | Framework *prompting LLM*: phân đoạn chủ đề + tri thức nhiều độ hạt | Ngữ cảnh mỗi đoạn = glossary + đoạn trước (+ tóm tắt chương về sau) |
| **DocLayout-YOLO** (Zhao et al.) | **Preprint arXiv 2410.12628** (không phải CVPR). Đóng góp: DocSynth-300K, GL-CRM. 85.5 FPS trên A100 (~11.7 ms). AGPL-3.0 | Tên bài, cơ chế "PALA" và con số 6.9 ms trong bản gốc là sai | Không dùng trong v0.1: PDF số đã có lớp text |
| **UniMERNet** (Gu et al.) & **CDM** (Wang et al.) | Hai bài riêng: UniMERNet CVPR 2026; CDM CVPR 2025. Có checkpoint `unimernet_tiny` (Apache-2.0) | CDM so LaTeX *dự đoán* với LaTeX chuẩn; **không** đo được ảnh cắt | UniMERNet: dự phòng cho công thức khó (sau v0.1). CDM: chỉ dùng cho inline math (§4) |
| **Attieh et al.** & **Zafar et al.** | EMNLP 2026 main, pp. 7601–7618 · EAMT 2026, pp. 399–411 (Pháp→Anh, y sinh) | Điểm hòa vốn của chưng cất phụ thuộc lưu lượng và batching; "100K cặp" chỉ là cỡ mẫu của một thí nghiệm, không phải giá trị tối ưu | Chỉ chưng cất khi đã có dữ liệu thật và lợi ích rõ ràng (§5.1) |

**Các khẳng định trong thiết kế gốc đã bị bác bỏ:**
- "Tổng chú ý bằng 1 nên Seq2Seq bỏ sót 0%": sai. Coverage model ra đời chính vì NMT dịch thiếu (Tu et al., 2016), và HalOmi dùng chính NLLB-600M để sinh lỗi bỏ sót.
- Seq2Seq có "Pointer/Copy attention" để chép thuật ngữ: T5/NLLB tiêu chuẩn không có cơ chế này.
- "CDM = 100% cho display math dạng crop": vô nghĩa, vì không có LaTeX dự đoán để so.
- NLLB-200 dùng cho sản phẩm: license CC-BY-NC.
- SLM 1.7B cho 50 người dùng chỉ cần 2.5–4 GB VRAM: KV-cache đã cần 8–14 GB.
- Các con số không có nguồn: TCR 68%, "85% inline math là 1D", sót thẻ < 0.2%, "nhanh 5–8×".

## 3. Engine dịch

### 3.1 Bằng chứng

| Nguồn | Kết quả | Hàm ý |
|---|---|---|
| WMT25 EN→VI, xếp hạng **sơ bộ tự động** (XCOMET-XL; tin tức/mạng xã hội/văn học, *không* phải văn bản khoa học) | Shy-hunyuan-MT 0.623 (hạng 1, bài dự thi của một đội) · Gemini-2.5-Pro 0.539 · GPT-4.1 0.533 · Gemma-3-12B 0.448 · Qwen2.5-7B 0.41 · NLLB 0.303 | LLM ≫ NMT nhỏ ở EN→VI. Model 7B mở có thể cạnh tranh |
| WMT25 Terminology | LLM có glossary trong prompt: 97–99% term accuracy cấp câu. NMT nhỏ: 17.5–72%. Cấp tài liệu: tốt nhất 79–84% | Glossary trong prompt + kiểm lỗi là đường đúng |
| MedEV (y khoa EN→VI) | LLM 8–9B: XCOMET 0.81–0.83. Model 0.5B thường dịch thiếu hoặc lạc đề | Dưới ~1,5B rủi ro cao |
| arXiv 2604.17794 | Qwen3-1.7B yếu cả với toán tiếng Việt *tiểu học* khi chưa fine-tune | Giải thích toán cần ≥ 4B; *dịch* thì cần đo |
| Thí nghiệm của dự án ([FINDINGS](../experiments/tool-eval/FINDINGS.md)) | gpt-4o-mini vẫn sai "term", "feedforward", "differentiation" | Model rẻ cần glossary có kiểm duyệt |

Chưa tìm được benchmark EN→VI cho văn bản **khoa học**. Số đo của chính dự án (§3.3) sẽ là bằng chứng chính.

### 3.2 Ứng viên (CPU-only)

| Tầng | Ứng viên | Vai trò | License |
|---|---|---|---|
| Bản nháp | `Helsinki-NLP/opus-mt-en-vi` (Marian ~75M), CTranslate2 int8 | Gần như tức thì, chất lượng thấp | *cần kiểm tra* |
| Chính / bản tinh | Qwen3-1.7B, Qwen3-4B, Gemma 3 4B (GGUF Q4, llama.cpp) | Cân bằng tốc độ/chất lượng | Qwen3: Apache-2.0; Gemma: Gemma Terms |
| Trần chất lượng local | Hunyuan-MT-7B, Seed-X-7B (GGUF Q4) | Có thể quá chậm trên CPU | *cần kiểm tra* |
| Tùy chọn | Endpoint kiểu OpenAI (Gemini free tier, OpenRouter, Ollama, API trả phí) | Cho người có key hoặc GPU | Theo nhà cung cấp |

### 3.3 Kế hoạch benchmark CPU (v0.0)

- **Dữ liệu:** 10 trang Goodfellow đã dùng trong FINDINGS, cộng 1–2 chương sách khác (ngoài ML).
- **Máy:** CPU laptop 12 luồng, không dùng GPU.
- **Đo:**
  - Tốc độ: token/giây (prompt và sinh), TTFP với một đoạn ~120 từ.
  - Chất lượng: chrF++, COMET-22 so với bản tham chiếu do model mạnh dịch rồi người sửa; danh sách lỗi P3 trong FINDINGS; tỷ lệ giữ thẻ.
- **Quyết định:**
  1. Model mặc định là model nhỏ nhất đạt cả "≥ tốc độ đọc" ([01 §4](01-product.md#4-định-nghĩa-nhanh-theo-trải-nghiệm-đọc)) lẫn "không còn lỗi P3".
  2. Nếu không model nào đạt cả hai thì dùng tầng bản nháp/bản tinh.
- **Đã chạy (2026-11-16):** dữ liệu thực tế là 63 mục từ bộ gold D2L thay cho trang Goodfellow; chưa có COMET. Qwen3-4B-Instruct-2507 đạt chrF++ 67,1, thẻ và thuật ngữ 100%, 12,4 token/s, TTFT 1,9 s. Chi tiết và giới hạn ở [kết quả](../benchmark/results/cpu/README.md).

## 4. Giao thức đánh giá

| Khía cạnh | Thước đo | Ghi chú |
|---|---|---|
| Chất lượng dịch | chrF++, COMET-22, MetricX-24 | Chấm **theo câu** (giới hạn đầu vào 512 / 1.536 token). XCOMET và CometKiwi là CC-BY-NC-SA: chỉ dùng để đánh giá nội bộ |
| Thuật ngữ | Term success rate theo chính sách (`TRANSLATE` → có target; `KEEP_EN` → có source; `PARENTHETICAL` → có "target (source)" ở lần đầu), cộng độ nhất quán cả chương | Chạy kèm một glossary ngẫu nhiên làm đối chứng (kiểu WMT25) |
| Bỏ sót / thêm | Căn câu nguồn–đích, độ phủ của word alignment; tỷ lệ độ dài chỉ là tín hiệu phụ | Báo cáo cận trên khoảng tin cậy 95%, không tuyên bố "0%" |
| Thẻ bảo vệ | % thẻ `<mK/> <cK/> <rK/>` giữ đúng trước và sau vòng kiểm lỗi | Có sẵn trong `core/qa.py` |
| Inline math | CDM so LaTeX trích được với LaTeX gốc (nguồn arXiv khi có) | Chỉ áp dụng cho inline |
| Display math / hình | Recall/precision và IoU của bbox so với nhãn tay | Ảnh cắt từ trang gốc không cần đo độ chính xác ký tự |
| Độ trễ | TTFP, token/giây, % thời gian người đọc phải chờ khi cuộn với tốc độ đọc giả lập | Theo [01 §4](01-product.md#4-định-nghĩa-nhanh-theo-trải-nghiệm-đọc) |

## 5. Hướng tương lai từ thiết kế gốc

Các ý tưởng sau từ giải pháp AI gốc vẫn có giá trị, nhưng **ngoài scope v0.1**:

### 5.1 Chưng cất model nhỏ chuyên EN→VI kỹ thuật
- **Dữ liệu:** các đoạn đã qua vòng kiểm lỗi mà app tạo ra, gồm glossary và thẻ. Không cần làm data tay.
- **Huấn luyện:**
  1. SFT với loss tăng trọng số ở vị trí thẻ (ý tưởng tag-preservation loss của bản gốc).
  2. Preference optimization trên các cặp (bản bị người dùng sửa glossary, bản đúng), theo Berger et al.
- **Đích:** model 1,5–4B, xuất GGUF, nhanh hơn trên CPU mà vẫn giữ chất lượng của teacher. Chỉ làm khi số đo cho thấy đáng (Attieh et al.).

### 5.2 Các thành phần hoãn

| Thành phần | Ứng viên đã nghiên cứu | Lưu ý |
|---|---|---|
| Trợ lý hỏi đáp / tóm tắt / giải thích công thức | Qwen3-4B/8B hoặc API | Qwen3-1.7B quá yếu với toán tiếng Việt. Mọi câu tóm tắt phải dẫn về block nguồn |
| TTS tiếng Việt học thuật | VieNeu-TTS v3 Turbo (song ngữ Anh–Việt, Apache repo, cần xác nhận license weights) | MeloTTS-Vi chỉ là bản fork cộng đồng. viXTTS và F5-TTS-Vi là phi thương mại. Đọc công thức tiếng Việt chưa có công trình trước; dự án `vietmath-tts` của tác giả là điểm xuất phát |
| Chrome extension | Theo mẫu pdf.js MV3: DNR khớp `responseHeaders` (Chrome ≥ 128), `webNavigation` cho `file://` | Người dùng phải tự bật "Allow access to file URLs". `<all_urls>` sẽ bị review kỹ, nên dùng quyền tùy chọn |
| Sách scan / PDF phức tạp | PaddleOCR-VL (Apache-2.0, OmniDocBench 96.34), MinerU (license riêng, bắt buộc ghi công), Marker | Rất chậm trên CPU; chỉ chạy cho các trang khó |

## 6. Đối thủ và nhu cầu

| Sản phẩm | Điểm mạnh | Khoảng trống so với dự án |
|---|---|---|
| Immersive Translate (3M người dùng trên Chrome Web Store; Pro $14.99/tháng) | Dịch PDF qua BabelDOC, giao diện có tiếng Việt, nhiều backend | Trả phí, cần cloud; dịch đè lên PDF |
| PDFMathTranslate / pdf2zh-next (38.4k sao) | Miễn phí, giữ display math | Lỗi P1–P4 đã đo; tập trung tiếng Trung |
| bilingual_book_maker (9.9k sao) | Ngữ cảnh cả phiên, glossary tự học, ra EPUB | Công thức trong PDF bị băm |
| DeepL / Google Translate Documents | Tiện | Không có OCR / layout yếu, thuật ngữ không kiểm soát được |
| Gemini trong Chrome, NotebookLM | Hỏi đáp, tóm tắt PDF | Không dịch đầy đủ, giữ bố cục |

**Nhu cầu ở Việt Nam:**
- Khoảng 2,1 triệu sinh viên đại học (2022).
- EF EPI 2025: Việt Nam xếp 64/123, kỹ năng đọc tốt nhất.
- Người Việt chi cho app AI tăng mạnh (Sensor Tower, nửa đầu 2026), nhưng sinh viên chủ yếu dùng gói miễn phí. Vì vậy **miễn phí + offline** là lợi thế thật, không chỉ là ràng buộc.
- Chưa có nghiên cứu nào đo việc người đọc Việt *thích* giữ thuật ngữ tiếng Anh, nên các chế độ `KEEP_EN` / `PARENTHETICAL` cần được kiểm chứng với người dùng.

## 7. License cần lưu ý

| Thành phần | License | Ảnh hưởng |
|---|---|---|
| PyMuPDF | AGPL-3.0 hoặc thương mại (Artifex) | Repo nên dùng **AGPL-3.0** (chủ repo quyết) |
| PDFMathTranslate, BabelDOC, DocLayout-YOLO (code) | AGPL-3.0 | Chỉ dùng để đối chứng |
| NLLB-200 | CC-BY-NC-4.0 | Không dùng làm mặc định |
| Qwen3 (1.7B / 4B / 8B), CTranslate2, UniMERNet, COMET-22 | Apache-2.0 / MIT | Dùng được |
| MinerU | Apache + điều khoản riêng (bắt buộc ghi công) | Nếu dùng phải ghi công |
| XCOMET, CometKiwi, viXTTS, F5-TTS-Vi | Phi thương mại | Chỉ dùng nội bộ hoặc không dùng |
