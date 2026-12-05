# Changelog

## [Unreleased]

### Added — Đa ngôn ngữ
- Chọn cặp ngôn ngữ: `scholarflow open sach.pdf --source zh --target vi` (hoặc `SCHOLARFLOW_SOURCE_LANG`/`SCHOLARFLOW_TARGET_LANG`). Hỗ trợ en vi fr de es pt it ru id th zh ja ko, mặc định en→vi.
- Prompt sinh theo cặp ngôn ngữ; prompt en→vi giữ nguyên từng chữ nên cache cũ vẫn dùng được. Cache tách theo cặp.
- Kiểm chất lượng theo ngôn ngữ: phát hiện chữ lạ (Hán, Kana, Hangul, Kirin, Thái) không thuộc ngôn ngữ đích lẫn bản gốc; tỉ lệ độ dài tính theo mật độ chữ (tiếng Trung/Nhật/Hàn ngắn hơn).
- Bảng thuật ngữ có sẵn chỉ dùng cho en→vi; cặp khác có file thuật ngữ riêng `glossary.user.<src>-<tgt>.json`.
- Giao diện hiện tên ngôn ngữ theo cặp đang dùng; thuộc tính `lang` đúng ngôn ngữ (đọc màn hình, font).
- Thử trên tài liệu thật (`experiments/multilang/`): D2L tiếng Trung (813 trang) zh→vi, sách Deep Learning cơ bản vi→en, bài DINOv3 en→fr/ja. Sửa theo kết quả: dòng tiếng Trung/Nhật/Hàn nối không chèn dấu cách; đoạn CJK cắt ở 。？！ với giới hạn 1/3 số ký tự; nhận font code Inconsolata/Consolas/Menlo/SourceCode (sách D2L-zh: 2.532 khối code không còn bị dịch); bỏ chân trang có số trang ("2.5. 自动微分 73"). Kiểm tỉ lệ độ dài theo chữ thật của đoạn (dòng code trong sách tiếng Trung không bị coi là tiếng Trung). `PARSER_VERSION` 12.
- `experiments/tiny/`: bench model 0,3–4B trên CPU (tốc độ, RAM, chrF, chấm mù bằng LLM cho vi/zh/ja/fr).

### Changed — Đọc không cuốn chiếu (v0.1.1)
- Nhảy trang (mục lục, số trang, link, tìm kiếm, Alt+←/→) giữa lúc đang dịch: đoạn cũ bị hủy, chữ đầu ở trang mới sau ~2,0 s thay vì 9–14 s (đo với tốc độ của Qwen3-4B trên CPU).
- Lướt nhanh: vị trí đọc chỉ gửi khi dừng ≥ 600 ms; lướt 30 trang rồi dừng, chữ hiện sau ~2,2 s thay vì 9,3 s.
- Câu ngữ cảnh của đoạn trước chỉ dùng khi cùng mục; mỗi block có `section` lấy từ mục lục của PDF. `PARSER_VERSION` 6.
- Breadcrumb mục lục trong prompt: thử A/B trên 78 mục đa nghĩa, không cải thiện (chrF++ +0,2, trong sai số) mà chậm thêm 0,18 s, nên không dùng (`experiments/breadcrumb/`).
- Đã kiểm chứng: llama-server dừng request khi client ngắt kết nối (`experiments/cancel/`).

### Added — Trình đọc PDF cơ bản (v0.1-reader)
- Panel PDF dùng viewer của pdf.js: bôi đen và copy chữ, tìm kiếm (Ctrl+F, số kết quả, trước/sau), zoom (Ctrl ±, vừa chiều rộng, vừa trang), ô số trang (Ctrl+L), link trong sách, Alt+←/→, kích thước thật từng trang.
- Đồng bộ cuộn hai chiều: cuộn panel PDF thì bản dịch đi theo, và ngược lại (panel nào đang được cuộn thì dẫn).
- Thanh bên: mục lục của PDF và danh sách chú thích; bấm để nhảy, panel dịch đi theo.
- Highlight 4 màu và ghi chú (gắn với đoạn chữ, hoặc ghim lên trang). Lưu trong SQLite, không sửa file PDF gốc.
- Mở lại sách thì về đúng trang và mức zoom lần trước.
- "Xuất PDF": tải bản sao có highlight và ghi chú, mở được bằng Evince, Okular, Adobe.
- API: `/api/annotations`, `/api/state`, `/api/export`, có kiểm tra dữ liệu (sai trả 422).
- Test: API, store, xuất PDF (file gốc không đổi); test đơn vị tọa độ ở frontend (`npm test`).


### Đọc song song (UI)
- Rê chuột lên một đoạn trong PDF: đoạn dịch tương ứng sáng lên và tự cuộn vào tầm nhìn (trước chỉ có chiều Việt → Anh).
- Đoạn đang dịch giữ chiều cao bằng bản gốc, chữ chảy vào không đẩy chỗ đang đọc.
- Nút Giao diện: theo máy / sáng / tối, nhớ qua lần mở sau; chế độ tối đảo màu trang PDF như chế độ đêm của Evince.
- Kiểm tra trên trình duyệt: `experiments/ui/ui_check.mjs` (5/5).

### Sách thật lớn (v0.1.2, xem docs/04)
- Nút "Dịch trước chương": dịch sẵn cả chương khi trang đang đọc đã xong, hiện số đoạn còn lại.
- Bỏ tiêu đề trang cỡ chữ thường (RL book: −617 lượt dịch). Nhãn "Chờ dịch" / "Đang dịch…".
- UC8: dừng con trỏ 0,4 s trên đoạn chưa dịch thì đoạn đó được dịch ngay (chờ 4–98 s → 1,4–3,7 s).
- Ký hiệu toán và chữ ghép đúng với PDF có ToUnicode sai (θ, π, α, ∈, "different").
- Mã giả (Algorithm) hiển thị thành ảnh, không còn bị dịch như văn xuôi.
- Sửa: PDF của sách cũ hiện cạnh bản dịch sách mới (cache trình duyệt); Alt+← sau khi gõ số trang; "Đang tìm…" khi tìm trên sách lớn.
- RAM: llama-server `--no-repack` (2,4 GB → 0,7–0,8 GB, cùng tốc độ); panel dịch chỉ render ±3 trang (188k → 13k node DOM, tab −270 MB); ảnh crop giới hạn 64.
## [0.1.0] - 2026-11-18

### Added — Reader local v0.1
- `scholarflow open book.pdf`: mở sách trong trình duyệt, PDF gốc bên trái, bản tiếng Việt reflow bên phải; đoạn đang đọc được dịch trước, chữ hiện dần; parse và bản dịch được cache.
- Parser PDF mức ký tự (`adapters/pdf_parser.py`): công thức trong dòng → LaTeX (chỉ số, phân số, chữ đậm/thư pháp, ∑ của CMEX), code và tham chiếu thành thẻ bảo vệ, gộp đoạn qua dòng và qua trang, display math và hình hiển thị bằng ảnh cắt, cắt đoạn dài tại ranh giới câu. Chương 6 Goodfellow: 750 cụm toán, 0 lỗi KaTeX.
- API FastAPI + SSE (`api/app.py`), chỉ nhận Host `127.0.0.1`/`localhost`.
- UI (`web/`): PDF.js render lười, KaTeX, chế độ Tiếng Việt / Song ngữ, đồng bộ cuộn hai panel, vệt đánh dấu đoạn đang xem ở cả hai bên, sửa thuật ngữ và chỉ dịch lại các đoạn bị ảnh hưởng.
- Glossary khớp cả dạng số nhiều (`-s`/`-es` và `-y` → `-ies`), chuẩn hóa Unicode NFC, và bổ sung 12 thuật ngữ Attention/Transformer vào `glossary_seed.json`.
- Kiểm lỗi QA (`core/qa.py`): chuẩn hóa Unicode NFC khi đối chiếu thuật ngữ và phát hiện ký tự CJK lọt vào bản dịch.
- Lệnh `python -m scholarflow.bench ttfp`: đo TTFP end-to-end kèm chốt bảo vệ RAM (`--min-ram-mb 3500`, áp dụng cả cho `cpu-eval`).
- Giấy phép `AGPL-3.0` (`LICENSE`), tương thích với PyMuPDF.
- Test: parser (PDF tự sinh), QA, glossary, pipeline, scheduler, API, benchmark.

### Changed — Parser
- Nhận biến in nghiêng đứng riêng (font Times/STIX/Word) là toán; thêm họ font toán STIX, Latin Modern, Libertinus, NewTX, TX/PX, Asana, XITS; bỏ ký tự điều khiển và U+FFFD khỏi LaTeX. `PARSER_VERSION` 5 (cache parse cũ tự mất hiệu lực).

### Fixed
- Sửa glossary đúng lúc một đoạn đang dịch: lượt chạy cũ bị hủy, không ghi kết quả cũ vào cache dưới khóa mới, tab đang mở nhận trạng thái mới.
- Đoạn dịch lỗi (model chưa sẵn sàng) được thử lại sau 10 s thay vì lỗi mãi.
- UI tự gửi lại vị trí đọc (`POST /api/focus`) khi SSE kết nối lại sau khi backend khởi động lại.

### Added — Benchmark model trên CPU (v0.0 S0.2)
- `scholarflow.bench cpu-eval`: chạy từng GGUF qua `llama-server` (build native, AVX-512) hoặc model CTranslate2, dịch tập gold bằng đúng prompt của app, đo chrF++, giữ thẻ, thuật ngữ, calque, dịch thiếu/thừa, TTFT và token/s. Nhóm phụ thuộc `bench` (sacrebleu, ctranslate2, sentencepiece).
- Kết quả lần 1 (`benchmark/results/cpu/`, 63 mục, i5-11400H): **Qwen3-4B-Instruct-2507 được chọn làm model mặc định** (chrF++ 67,1; thẻ/thuật ngữ 100%; 12,4 token/s; TTFT 1,9 s). Gemma 3 4B 66,1 nhưng dịch thừa ngữ cảnh; Qwen3-1.7B nhanh (TTFT 0,75 s) nhưng yếu hơn; opus-mt bị loại (31,9); Hunyuan-MT-7B dừng giữa chừng vì quá chậm trên CPU (~6 token/s, output dài gấp ~3 lần).

### Added — Benchmark EN→VI v0.0 (pipeline sinh ground truth)
- `benchmark/`: đặc tả bộ benchmark (`README.md`) và chuẩn dịch cho ground truth (`guidelines.md`: sát nghĩa nhưng trôi chảy, thuật ngữ, thẻ, ngữ cảnh).
- `scholarflow.bench` (`python -m scholarflow.bench` / `make bench-*`):
  - `extract`: D2L Markdown (CC BY-SA 4.0, commit `23d7a5a`) → 7.150 đơn vị. Công thức trong dòng giữ LaTeX gốc dưới thẻ `<mK/>`, tham chiếu `<rK/>`, code `<cK/>`; bỏ code block, tab theo framework, bảng; `\$` là ký hiệu tiền, không phải công thức.
  - `sample`: lấy mẫu phân tầng 250 mục (công thức dày/nhẹ, cạnh công thức display, chú thích hình, tham chiếu/code, từ đa nghĩa, văn xuôi, tiêu đề), tối đa 3 mục/file, trải trên 121 file.
  - `export` / `import`: xuất 13 lô prompt cho chatbot frontier, nhập câu trả lời JSON thành `vi_draft` kèm kiểm lỗi tự động (thẻ, thuật ngữ, độ dài).
  - `review` / `apply-review`: trang HTML offline để duyệt (render KaTeX, xem trước, ngữ cảnh và ảnh, trạng thái Đúng/Đã sửa/Loại, tải `review.json`) → gộp thành bản gold `vi`.
- `benchmark/translate_agy.sh`: dịch nháp bằng Antigravity CLI (`agy -p`, Gemini 3.8 Flash High), 3 lô song song, chạy lại được; output rỗng tính là lỗi.
- Lượt biên tập trôi chảy (`benchmark/revise_prompt.md`, lệnh `revise` có kiểm lỗi chặn và lưu `draft_history`): 10 agent Claude Sonnet song song sửa 215/250 bản nháp, không bản nào làm hỏng thẻ/thuật ngữ, phát hiện và sửa 2 lỗi nghĩa. Các dấu hiệu văn cứng giảm mạnh ("chúng ta" 266→11, "đối với" 34→5, "Lưu ý rằng" 20→2, "được" 204→124). Trang duyệt hiển thị ghi chú biên tập và bản nháp trước.
- `benchmark/data/public/items.jsonl`: 250 mục, bản nháp đã qua dịch (Gemini 3.8 Flash) + biên tập (Claude Sonnet); chờ người duyệt.
