# Progress Log — JobMatch

> Project 2 of the intern portfolio. Backend for the CV–JD skill gap analyzer.
> Model: [vietnamese-job-skill-ner](https://github.com/phamthaic4/vietnamese-job-skill-ner) (v1.0.0).

> **Hiện tại 2026-11-29:** checkpoint `7ebe4bd` đã push, CI GitHub xanh. Đợt chuẩn bị production mới đã kiểm local (226 backend / 42 production browser), chưa commit/push/deploy; người dùng chọn chốt ngân sách trước khi tạo dịch vụ cloud. Xem mục cuối file; các số 118/29 và giới hạn "chưa OCR" bên dưới là lịch sử.

## Week 6 — 2026-10-21 (Backend skeleton + model integration)

### Done
- [x] Repo `jobmatch` (public) — <https://github.com/phamthaic4/jobmatch>
- [x] `backend/app/config.py` — settings đọc từ env (`JOBMATCH_MODEL_BACKEND`, `JOBMATCH_MODEL_DIR`, …)
- [x] `backend/app/schemas.py` — Pydantic v2 (`ExtractSkillsRequest` / `ExtractSkillsResponse` / `SkillSpan` / `HealthResponse`)
- [x] `backend/app/services/ner_model.py` — **tự tải checkpoint từ release của Proj 1** (verify sha256) + inference 2 backend
- [x] `backend/app/services/normalizer.py` — synonym map (`ReactJS`→`react`, `K8s`→`kubernetes`, `C++`→`c/c++`…)
- [x] `backend/app/routers/skills.py` — `POST /extract-skills`
- [x] `backend/app/main.py` — FastAPI app, `GET /health`, CORS, warm model lúc startup
- [x] `scripts/benchmark.py` + `scripts/profile_inference.py`
- [x] `backend/tests/` — 28 test (normaliser unit + API end-to-end), ruff config trong `pyproject.toml`
- [x] `.github/workflows/ci.yml` — lint + unit test + API test (tải weights từ release Proj 1) → **CI xanh**
- [x] README + LICENSE + `.env.example` + `models/README.md`

### Kết quả đo được
| Backend | Câu ngắn (28 token) | Câu JD đầy đủ (69 token) |
|---|---|---|
| ONNX Runtime | **12.2 ms** | 37.3 ms |
| transformers (PyTorch) | 30.5 ms | 54.3 ms |

Số của Proj 1 (ONNX 12.55 ms / PyTorch 35.39 ms) → **service này chạy đúng model đó, đúng cách đó**.

### Bài học
- `lru_cache` trên **method** → ruff B019 (giữ instance sống mãi). Chuyển sang dict trên instance.
- ONNX **chậm hơn** PyTorch khi set `intra_op_num_threads=1` (94 ms vs 47 ms). Bỏ option → ONNX 12.2 ms.
- PhoBERT **chỉ có slow tokenizer** → `word_ids()` không dùng được (transformers v5). Phải tokenize từng từ + tự track word index. Cache `word → ids` giúp tokenizer chỉ tốn 0.04 ms.
- `type(span)(...)` trong router tạo instance của **dataclass**, không phải Pydantic model → validation error. Phải import đúng class `SkillSpan` từ `schemas`.
- Ruff bắt được **2 dict key trùng** trong synonym map (`"c sharp"`, `"node js"`) — lỗi im lặng, key sau ghi đè key trước.
- `Invoke-RestMethod` với body tiếng Việt phải encode **UTF-8 bytes** + `charset=utf-8`, nếu không JSON parse fail.

### Next week (Week 7)
- [ ] `POST /match` — CV skills vs JD skills → `{ matched, missing, extra }`
- [ ] `POST /interview-prep` — Gemini sinh 5 câu hỏi từ skill thiếu
- [ ] `backend/app/prompts/interview.txt` — prompt template
- [ ] `.env` + error handling khi thiếu `GOOGLE_API_KEY`

## Week 7 — 2026-10-29 (Match + Gemini)

### Done
- [x] `backend/app/services/matcher.py` — **hàm thuần**: `compare_skills()` → `MatchResult(matched, missing, extra, score, tfidf_cosine, overlap_ratio)`; `hybrid_score()` cho tuần 11
- [x] TF-IDF với `analyzer` riêng, **1 skill = 1 token** → `machine learning`, `c/c++`, `ci/cd` không bị tokenizer mặc định xé
- [x] `POST /match` — trả `score_breakdown` (2 thành phần + công thức) để điểm số giải thích được, không phải số magic
- [x] `backend/app/services/gemini.py` — gọi Gemini **REST bằng httpx** (không SDK), `responseSchema` ép JSON, `thinkingBudget=0`, retry 429/5xx (3 lần, backoff mũ)
- [x] `backend/app/prompts/interview.txt` — focus vào skill thiếu; CV đã phủ hết JD thì hỏi chính skill trong JD
- [x] `POST /interview-prep` — **tự tính lại gap** (client không gửi gap vào) → không bao giờ lệch với `/match`; thiếu key → **503**, Gemini lỗi → **502**
- [x] `backend/app/config.py` — `GOOGLE_API_KEY`, `JOBMATCH_GEMINI_MODEL`, `JOBMATCH_GEMINI_TIMEOUT`; `/health` thêm `gemini_configured`
- [x] `backend/tests/` — thêm **30 test** (17 matcher unit + 13 API): gap, synonym, thứ tự, rỗng, trùng, điểm, retry/502/503/malformed JSON
- [x] `ruff check` sạch · `pytest` **58/58 xanh**

### Kết quả đo được
| Hạng mục | Số |
|---|---|
| Test | 55 nhanh + 3 slow = **58 passed** |
| `/match` (thuần Python, không model) | **0.52 ms**/call (1000 lần, ~6 skill/bên) |
| Ví dụ thật (CV 6 vs JD 6) | score **0.5685** = 0.6 × 0.5031 + 0.4 × 0.6667 |
| Gemini live | **3.3–3.9 s** / 3 câu hỏi (`gemini-2.5-flash`, thinking off) — đo 2026-11-07; tắt thinking đưa 8.5 s → 3.6 s |

### Bài học
- `google-generativeai` **đã EOL** (Google thay bằng `google-genai`) → chỉ cần 1 call thì gọi REST bằng httpx cho nhẹ image; được thêm: test swap `httpx.MockTransport`, không cần key/network.
- `gemini-2.5-flash` **mặc định bật thinking** (~900 token) → chậm gấp đôi cho việc không cần suy luận. `thinkingBudget: 0`.
- `responseSchema` + `responseMimeType: application/json` → không có prose để strip; nhưng vẫn phải validate lại (bỏ item thiếu `question`, coerce `medium` → `intermediate`).
- TF-IDF mặc định tokenize **theo từ** → `machine learning` thành 2 token, `c/c++` bị xé → phải viết `analyzer` riêng, join skill bằng separator không bao giờ xuất hiện trong skill.
- Chuẩn hoá **trước** khi so và **dedupe**: JD ghi cả `Kubernetes` lẫn `K8s` → sau normalise thành 2 `kubernetes`, mẫu số overlap bị thổi lên.
- `/interview-prep` tự tính gap thay vì nhận từ client: nếu client gửi gap sai, hai endpoint nói hai kiểu, không biết tin bên nào.
- Thiếu key là **lỗi triển khai** → 503; Gemini trả lỗi là **upstream** → 502. Đừng để cả hai thành 500.

### Known limitation — 2026-10-29 (đã kiểm chứng bằng model thật)

`/match` và `/interview-prep` chỉ nhận **list skill**; text CV/JD dừng ở `/extract-skills`.

- CV **không có mục "Kỹ năng"**, chỉ mô tả dự án → bóc đủ 7/7 skill (Python, FastAPI, PostgreSQL, Docker, Kubernetes, Redis, CI/CD), `/match` matched 7, score 0.8797 → **skill trong project vẫn được tính**, miễn NER bắt được.
- JD thêm `SQL` + `pytest` (CV có ghi "Tối ưu truy vấn SQL, viết test bằng pytest") → model **bỏ sót cả hai** → `/match` báo **missing oan**, score 0.6946; `/interview-prep` sẽ hỏi câu cơ bản về thứ ứng viên đã làm. `GitHub Actions` bị bóc thành `GitHub`.
- Đo lại 2026-11-07 với bản CV viết sát hơn: `pytest` **đã được bóc** (từ bullet "viết test bằng pytest"), `sql` **vẫn sót** → missing oan 1 skill, score 0.7952. Recall không ổn định theo cách diễn đạt — càng phải để user sửa được.
- Mất trên đường text → list: tên dự án/trách nhiệm, must-have vs nice-to-have, seniority, domain, provenance (liệt kê vs nhắc thoáng qua), câu gốc.

**Quyết định ban đầu:** chip editable để bù NER recall; evidence snippets cho interview chưa triển khai. Quyết định cập nhật 07/11 bổ sung `/infer-skills` sau deploy, nhận text nhưng chỉ đề xuất skill có evidence và cần user duyệt. Delimiter không tự bảo đảm chống prompt injection; quyền thay đổi điểm phải nằm ngoài LLM. Chi tiết: `PROJECT_PLAN.md` §1b–1d.

### Chưa làm
- [x] Gọi Gemini thật — **đã đo 2026-11-07**: 3.3–3.9 s cho 3 câu hỏi, `focus_skills` bám đúng gap (`sql`); hết gap → focus là toàn bộ skill JD và câu hỏi nâng cấp lên `advanced`
- [x] Commit tuần 7 = `d98ce28` (14 files) — **vẫn chưa push**

---

## Tuần 8 — Frontend Analyzer (2026-11-07)

Scope đã chốt **A — Analyzer tập trung** (không thành nền tảng tìm việc; chi phí & lý do: `PROJECT_PLAN.md` §1c).

### Đã làm
- `frontend/` — Next.js 15.5.29 (App Router, Turbopack) + TS + Tailwind v4 + lucide-react + Inter; `npm run build` ra 2 route tĩnh, First Load JS **126 kB**.
- `src/lib/`: `types.ts` (mirror `schemas.py`), `api.ts` (`ApiError` có `status`/`unreachable`, parse `detail` string **và** mảng validation 422), `store.ts` (session `localStorage` dùng chung 2 route — gap lấy từ `/match`, không bao giờ tự tính ở trình duyệt).
- Trang `/`: 2 textarea (có sample cố tình lộ false-missing) → `/extract-skills` ×2 → `/match`; **chip CV sửa được** (xoá/thêm, mỗi lần sửa gọi lại `/match`); ScoreCard giải thích từ `score_breakdown`; GapPanel matched/missing/extra.
- Trang `/interview`: đọc session thật, hiện `missing_skills` theo server, chọn 1–10 câu, render `{skill, difficulty, why}` + `focus_skills`.
- Sidebar: Analyzer · Luyện phỏng vấn · `So sánh JD` (label "sắp có", để dành tuần 11 — không link chết).
- CI job `web`: ESLint + `tsc --noEmit` + `npm run build` (4 job thay vì 3). Lúc checkpoint đầu chưa có test runtime; đợt rà soát 08/11 đã thêm Playwright chạy local, không bỏ kiểm thử vì lịch.
- Dọn phần thừa của `create-next-app`: xoá 5 SVG mặc định + `favicon.ico` logo Next, thay bằng `frontend/src/app/icon.svg`; viết `frontend/README.md` thật; thêm `.env.local.example` (vì `.env*` bị gitignore); `allowedDevOrigins: ["127.0.0.1"]` — dev log từng cảnh báo cross-origin khi mở bằng 127.0.0.1 thay vì localhost.

### Kiểm chứng (browser + curl, không dựa vào đọc code)
| Lái thử | Kết quả |
|---|---|
| Bấm "Phân tích gap" | score **0.7952**, matched 8 / missing `sql` / extra `websocket, github`, NER 94.4 ms |
| Thêm chip `sql` | rematch → **0.9002**, missing 0, CTA đổi nhãn theo gap |
| Xoá chip `postgresql` | về **0.7952**, `missingSkills` trong session đổi theo |
| Chip gõ tay `K8s`/`ReactJS` | `/match` normalise hộ → matched `kubernetes`, `react` |
| Sang `/interview` | sinh câu hỏi **thật** (3.9 s), 3 câu `postgresql`/`kubernetes` đúng gap, có `why` |
| TTL `/health` | pill đỏ "Không gọi được API ở http://127.0.0.1:8000" → bấm refresh tự hồi phục xanh |
| Stub 503 | alert + hướng dẫn thêm `GOOGLE_API_KEY` vào `.env` (gap vẫn dùng bình thường) |
| Session trống | trang interview hướng dẫn về Analyzer, không bấm nhầm |
| CV trống JD | alert client "Tin tuyển dụng đang trống" trước khi gọi API |
| Phủ 100% JD | score 1.0000, CTA "Luyện theo kỹ năng JD" (không còn "0 kỹ năng thiếu") |
| Rộng 320 px | Kiểm tra ban đầu chưa đủ chứng minh viewport thật; đã thay bằng Playwright `setViewportSize(320, 740)` trong đợt rà soát 08/11. |
| Console | sạch, chỉ 1 info React DevTools |

### Bài học
- **Chip editable chứng minh giá trị bằng số**: 0.7952 → 0.9002 chỉ bằng một lần gõ — đúng bài NER recall, 0 chi phí AI.
- Sample CV/JD nên **cố tình lộ lỗi hệ thống**: CV chỉ ghi skill trong bullet dự án + JD đòi `SQL`/`pytest` → demo tự kể chuyện false-missing, người xem thấy ngay vì sao cần chip.
- Interview page từng **đoán gap ở client** → lệch với `/match` khi có synonym; sửa bằng cách lưu `missingSkills` từ response của `/match`.
- Nhãn CTA tính theo `missing_count` sinh ra "Sinh câu hỏi từ **0** kỹ năng thiếu" — edge case chỉ lộ ra khi bấm thử, không lộ khi đọc code.
- `aria-label="Xoá sql"` khớp cả `postgresql` (đuôi "sql") — tìm phần tử bằng substring trong test thì phải neo `$`.
- Touch target 16 px cho nút xoá chip quá nhỏ → 24 px, giữ nguyên hình dáng chip.
- **Đính chính 08/11:** nhận định ban đầu rằng 8 advisory chỉ sửa được bằng Next 16 và không thể ảnh hưởng runtime là không đủ căn cứ. Đã sửa bằng override PostCSS/minimatch có phiên bản vá, giữ Next 15; clean install + `npm audit` hiện báo 0. Không trì hoãn cảnh báo bảo mật chỉ vì lịch.
- **Demo thật lộ bug mà test mock không lộ**: `/interview-prep` trả 500 vì httpx 0.28.1 không parse được `NO_PROXY=[::1]` khi tạo client. Fallback `trust_env=False` đã xử lý; test MockTransport ban đầu vẫn bỏ qua proxy parsing. Rà soát 08/11 bổ sung test tạo `httpx.Client` thật, không gọi mạng, cho cả NO_PROXY hợp lệ và IPv6. Trên Windows phải xoá biến lowercase trước khi set uppercase vì tên biến không phân biệt hoa/thường.

### Việc còn lại của tuần 8
- [ ] Push `d98ce28` + commit tuần 8 (chờ bạn duyệt — chưa push lần nào)

### Tuần 9 — thứ tự công việc (cập nhật 2026-11-08)
Ưu tiên **hoàn thiện scope hơn lịch** theo yêu cầu đã chốt; không bỏ kiểm thử hoặc UX vì số ngày còn lại.
1. Rà soát và sửa checkpoint tuần 8 bằng kiểm thử hồi quy trên trình duyệt.
2. **Docker** (api + web + compose) — xác minh runtime để chuẩn bị triển khai.
3. `/extract-skills` nhận PDF → pypdf; PDF scan không có text phải trả lỗi rõ.
4. Dropzone PDF + highlight inline theo `spans` + progress log.
5. Evidence snippets cho interview chưa triển khai; không coi mốc 10/11 là lý do cắt. `/infer-skills` vẫn theo quyết định riêng: sau deploy.

### Quyết định 2026-11-07 — LLM được vào, nhưng chỉ ở cửa "đề xuất"
Bạn hỏi ca "CV/JD không liệt kê skill nhưng ý nghĩa trong project/research thì có". Tách ra thành 2 ca:
- **Ca A** (skill *có* trong text, nằm ở bullet dự án) → **đã xử lý**, bằng PhoBERT NER + chip editable, **không cần LLM**. Đo thật: CV chỉ có project → 7/7 skill, score 0.8797.
- **Ca B** (skill *không* có trong text, phải suy ra: "ví điện tử" → bảo mật thanh toán) → **chưa có**, và từng bị gạch ở §1b ("không đưa full context cho LLM"). Nay chốt làm **sau deploy tuần 10**, ở tuần 11: `POST /infer-skills` — LLM đề xuất kèm `evidence`, UI hiện chip viền đứt, **user bấm chấp nhận** thì mới vào `/match`. LLM không bao giờ ghi vào `matched`/`missing`/`score`. 3.5h. Thiết kế + ràng buộc: `PROJECT_PLAN.md` §1d.
- Thứ tự do bạn chọn: làm `/infer-skills` sau deploy. Không dùng áp lực lịch để cắt phần suy luận đã chốt hoặc kiểm thử của Analyzer.


### Checklist tuần 8 (đã phát động 2026-10-29, làm xong 2026-11-07)
> Scope UI đã chốt = **Analyzer tập trung**, KHÔNG biến thành nền tảng tìm việc (auth/DB/tracker/chatbot) — phân tích chi phí và lý do: `PROJECT_PLAN.md` §1c.

- [x] Scaffold `frontend/` — Next.js 15 + TS + Tailwind v4 + lucide-react + Inter (**không** shadcn/ui: 2 trang thì tự viết Card/Chips ~100 dòng, nhẹ hơn và không thêm 1 dependency chain)
- [x] Sidebar: Analyzer · Luyện phỏng vấn · So sánh JD (label "sắp có", tuần 11)
- [x] Layout 2 textarea CV/JD → gọi `/extract-skills`
- [x] **Chip skill editable** — bù false-missing của NER, 0.7952 → 0.9002 khi thêm `sql`
- [x] Panel gap (matched / missing / extra) → gọi `/match`
- [x] **Explainable Match Score**: verdict + % + đóng góp/kỹ năng từ `score_breakdown`, không API mới
- [x] Panel interview prep → gọi `/interview-prep` (Gemini thật)
- [x] Checkpoint: demo end-to-end localhost, đủ 4 panel — xem bảng "Kiểm chứng" ở trên

## Rà soát chất lượng + Docker — 2026-11-08

### Đã sửa và kiểm chứng
- Thay đổi text CV/JD hoặc xoá form huỷ điểm cũ và dữ liệu interview; quay lại Analyzer khôi phục phiên phân tích thành công gần nhất.
- Serialize sửa chip, bỏ qua response muộn sau reset/navigation; không để request cũ ghi lại localStorage.
- Cho sửa cả CV/JD khi NER trả rỗng; CV trống vẫn so được với JD; xoá skill JD cuối cùng ẩn điểm đến khi sửa lại.
- Validate session lưu trong browser, bỏ dữ liệu hỏng/định dạng cũ. CV/JD text lưu localStorage, không phải kho dữ liệu riêng tư; nút Xoá dọn phiên.
- Deadline client: health 5 s, extract/match 60 s, interview 200 s; lỗi sinh lại không hiện câu hỏi cũ. Health chỉ báo Gemini đã cấu hình, không giả định upstream đang hoạt động.
- Thanh đóng góp overlap bằng nhau cho mỗi skill; nhãn diễn tả độ phủ skill, không kết luận ứng viên đáp ứng toàn bộ công việc.
- Gemini validate envelope, finishReason, đủ trường không rỗng, difficulty và đúng số câu; dữ liệu upstream lỗi trả 502. Test proxy dùng constructor httpx thật, không chỉ MockTransport.
- Npm override PostCSS 8.5.32 + minimatch 11.0.5 và tạo lại lockfile sạch; giữ Next 15.5.29, `npm ci && npm audit` báo **0 vulnerabilities** (không phải bảo đảm không còn mọi lỗ hổng).

### Bằng chứng chạy
| Kiểm tra | Kết quả |
|---|---|
| Backend Windows | **70 passed**, Ruff sạch; còn cảnh báo deprecation từ FastAPI/Starlette test client |
| Backend Linux image, tắt mạng | **70 passed**; ONNX inference thật trả Python/Docker/Kubernetes |
| TypeScript + ESLint | Pass |
| Playwright Chromium | **17/17** ở dev server và **17/17** trên frontend production Docker; API được mock trong bộ hồi quy |
| Docker build | API Python 3.12 CPU + web Node 22 standalone đều build thành công |
| Compose | API + web **healthy**; healthcheck yêu cầu model_loaded, không chỉ HTTP 200 |
| Browser với API thật | Sample score **0.7952** → thêm SQL → **0.9002**; console không lỗi |
| Gemini thật trong Docker | Yêu cầu 1 → đúng 1 câu, **2.03 s**; yêu cầu 10 → đúng 10 câu, **7.54 s**; cả hai HTTP 200 |
| Mobile | Viewport Chromium thật **320 × 740**, không tràn trang; thêm test chip dài |
| Image isolation | Cả hai chạy non-root, không có `.env`/API key baked; API nạp model được với `--network none` |

### Docker và cách kiểm tra
- Root `Dockerfile`: bake đúng 6 file ONNX/tokenizer, verify checksum ONNX; `JOBMATCH_ALLOW_DOWNLOAD=0`, HuggingFace offline ở runtime.
- `frontend/Dockerfile`: multi-stage + standalone output. `NEXT_PUBLIC_API_URL` là URL browser tại build-time, không dùng hostname Docker `api`.
- `.dockerignore` hai phía dùng allowlist; `.env` chỉ được Compose đọc để inject key runtime.
- Chạy `docker compose -f infra/docker-compose.yml up --build -d --wait`, xem `docker compose -f infra/docker-compose.yml ps`; mở `http://127.0.0.1:3000`. Lần build đầu cần weights local và mạng tải dependency; README có lệnh chuẩn bị.
- Tự check: phân tích sample → thêm SQL → sang interview → quay lại Analyzer → sửa text hoặc Xoá, điểm/phiên cũ phải biến mất.

### Chưa hoàn tất tại checkpoint Docker 08/11
- PDF/UI còn pending ở checkpoint này; đã được triển khai và xác minh trong mục 09/11 bên dưới.
- Chưa commit/push đợt này; chưa deploy public hoặc chạy CI trên GitHub.
- `/infer-skills` vẫn **sau deploy** theo lựa chọn của bạn; hiện Gemini chỉ sinh câu hỏi từ list skill, không suy luận CV/JD và không làm LLM judge.

## Week 9 · PDF + highlight + progress — 2026-11-09

### Đã hoàn tất và kiểm chứng local
- `/extract-skills` nhận JSON hoặc multipart một PDF, trả source `text`, `page_count`, `warnings`, skill duy nhất và mọi lượt nhắc trong `spans`. JSON giữ whitespace gốc; offsets là Unicode code points, không phải UTF-16.
- PDF tối đa **5 MiB / 20 trang / 8000 ký tự**; chặn body lớn ngay khi đọc stream, không dựa riêng Content-Length. File sai loại trả 415, vượt giới hạn 413; file hỏng, mã hoá, không trang, scan-only hoặc quá thời gian trả 422 có hướng dẫn.
- pypdf chạy subprocess **15 s**, giới hạn stream trang đã giải nén **2 MiB**, address space **512 MiB trên Linux**. Multipart temporary files được đóng, không lưu PDF gốc lâu dài.
- NER dùng cửa sổ chồng lấn và source offsets toàn tài liệu, không bỏ phần sau cửa sổ đầu; giữ first-subword và chọn ngữ cảnh tốt hơn ở vùng overlap. Có test skill cuối PDF dài với model thật.
- UI chọn/thả PDF → preview text có thể sửa → người dùng bấm phân tích. Chỉ tái sử dụng extraction khi text còn nguyên; upload không tự tính điểm.
- Highlight đúng source, an toàn với HTML và ký tự ngoài BMP; chip thêm tay không có highlight giả. Sửa text xoá evidence/điểm cũ; source spans và cảnh báo trang thiếu text khôi phục cùng phiên thành công.
- Progress là trạng thái request PDF/extract/match/interview, không phần trăm giả. Sửa JD khi upload không huỷ PDF; đổi CV/file, Xoá hoặc navigation chặn response cũ quay lại.

### Bằng chứng chạy
| Kiểm tra | Kết quả |
|---|---|
| Backend Windows | **118 passed**, Ruff sạch; còn cảnh báo deprecation TestClient từ dependency |
| Backend Linux image, `--network none` | **118 passed**, gồm PDF worker với memory cap và model thật ở cuối PDF dài |
| TypeScript + ESLint | Pass |
| Production frontend/API build | Pass; Compose hai container **healthy** |
| Chromium hồi quy | **29/29** dev và **29/29** production Docker; API mock để kiểm tra ổn định lỗi/race |
| PDF tiếng Việt thật qua browser + Docker | **173 code points** giữ đúng; 8 lượt highlight, Python lặp hai lần; upload chưa gọi `/match` |
| Match thật từ PDF | **0.5701** → thêm SQL → **0.7809**; sửa text xoá spans/điểm cũ, phân tích lại qua API |
| PDF lỗi thật qua browser | Scan dạng ảnh, mã hoá và file hỏng đều báo lỗi; giữ text cũ nhưng bỏ điểm/phiên cũ |
| PDF một trang đọc được + trang trống | Cảnh báo trang 2, khôi phục sau khi sang interview rồi quay lại |
| Mobile + reset | **320 px** không tràn trang; Xoá dọn localStorage; không JavaScript page error |

Ảnh kiểm tra local (gitignored): `frontend/test-results/pdf-analyzer-desktop.png`, `frontend/test-results/pdf-analyzer-mobile.png`. Lần chạy Playwright tiếp theo có thể dọn thư mục này.

### Giới hạn và việc kế tiếp
- **Chưa OCR**. Font lạ, thứ tự nhiều cột hoặc phần ảnh trong trang có text vẫn có thể mất/sai nội dung; phải preview và chỉnh sửa. Kiểm chứng trên fixture không thay thế benchmark bộ CV đại diện.
- Memory cap chỉ áp dụng Linux, không Windows/macOS; giải nén xảy ra trước kiểm tra stream-size. Đây không phải sandbox đầy đủ hay giới hạn tổng tải/concurrency; cần đánh giá tài nguyên/rate limit khi triển khai public.
- NER vẫn có thể bỏ sót/gộp sai skill; `REST API` trong fixture chỉ được nhận `REST`. Windowing sửa việc mất phần đuôi, không chứng minh tăng F1 hay độ thành thạo ứng viên; chip chỉnh tay vẫn cần thiết.
- **Checkpoint bắt buộc tuần 9 PDF/UI/Docker local đã đạt.** Tiếp theo chuẩn bị deploy Railway API + Vercel web và smoke test hosted; chưa commit/push/deploy public, cần duyệt trước các hành động đó.
- Evidence snippets cho interview vẫn pending optional, không tự cắt theo lịch. `/infer-skills` giữ thứ tự sau deploy; không có LLM judge hoặc tự sửa score.

## OCR/JPG/PNG — tiếp tục 2026-11-29

### Đã sửa
- OCR opt-in `JOBMATCH_ENABLE_OCR=1`, mặc định tắt theo scope đã chốt; text PDF/JSON không cần engine. Compose truyền flag runtime; Docker cài Tesseract/vie/eng, không dùng dịch vụ OCR ngoài hay gửi CV sang Gemini.
- Ảnh cũng chạy trong worker, deadline toàn tài liệu 15 s; mỗi lệnh OCR 8 s. Timeout dọn process tree, không chỉ Python parent. Linux cap 512 MiB mỗi process được kế thừa bởi Tesseract; không có cap tương đương trên Windows và không phải sandbox/concurrency limit.
- Giới hạn 16 triệu pixel trước decode/render, JPEG/PNG thực sự, kiểm tra extension/MIME/signature, lỗi file hỏng/bomb/quá dài; EXIF orientation và nền trắng cho transparency. PDF chỉ OCR trang không có text, đóng renderer cả khi lỗi, giữ warning/lý do thiếu công cụ/ngôn ngữ cho trang thất bại.
- PNG nhiều khung bị từ chối, không âm thầm đọc khung đầu. Phát hiện NumPy/OpenBLAS không import được dưới cap Linux 512 MiB với thread pool mặc định; đã tái hiện trên image Linux và xác minh import được khi giới hạn thread. Giới hạn BLAS/OpenMP chỉ truyền vào worker, không thay cấu hình thread của model NER.
- Thiếu pytesseract không còn có nguy cơ `UnboundLocalError`; kiểm tra đủ `vie` và `eng` trước OCR, không âm thầm fallback English. Windows auto-detect đường dẫn cài chuẩn hoặc dùng `JOBMATCH_TESSERACT_CMD`.
- UI hết nhãn chỉ dành cho PDF và chuỗi tiếng Việt lỗi; thông báo preview/cache/progress/lỗi dùng chung tài liệu. Ảnh/OCR vẫn preview-only; chỉnh sửa text vô hiệu spans/score, không tự match/giả highlight.
- CI bổ sung Playwright vào job web và OCR thật vào integration (apt Tesseract/vie/eng + font); **chưa push/chạy GitHub**, không coi cấu hình là CI xanh.

### Kiểm chứng hiện tại
| Kiểm tra | Kết quả |
|---|---|
| Backend Windows, OCR opt-in | **170 passed**, gồm Tesseract thật cho PNG/JPEG/PDF scan và OCR → model NER thật |
| Backend Linux image, `--network none`, OCR opt-in | **170 passed** trên image API mới, test files mounted readonly |
| Chromium dev | **39 passed, 1 skipped** — 39 API-mock regression; smoke document riêng opt-in |
| Chromium production Docker + CV người dùng | **40 passed** — 39 mock + 1 browser API/OCR/model thật, không gọi Gemini |
| Ruff / TypeScript / ESLint | Đạt |
| Docker build web | Đạt, `npm ci` trong image báo 0 known vulnerabilities |
| Docker API/web runtime | Rebuild + **recreate** thành công; hai service healthy ở `:8000`/`:3000`, OCR bật ở API hiện chạy |

Windows đã có Tesseract nhưng không nằm trên PATH và chỉ có eng/osd. Đã cài pytesseract từ pip cache; kiểm thử thật dùng `vie.traineddata` official tessdata_fast 4.1.0 + bản eng hiện có trong thư mục temp được duyệt, đặt `TESSDATA_PREFIX` **chỉ trong process test**. Không sửa `.env`, PATH hay dữ liệu cài đặt hệ thống. Không có benchmark OCR trên bộ CV đại diện; kết quả fixture chỉ xác nhận chức năng.

Build API đầu tiên dừng khi tải 167.5/209.5 MB CPU PyTorch do read timeout mạng. Đã tách layer PyTorch khỏi requirements còn lại, thêm BuildKit pip cache (không vào runtime image), read timeout 120 s và retries=5; build lại **đã thành công**. Không đổi backend mặc định hoặc loại bỏ kiểm thử để né lỗi mạng. CI browser chạy trước production build để không dùng lại `.next` build làm dev artifact; API URL mock có thể cấu hình cho production test.

### Đính chính sau phản hồi người dùng: localhost cũ không có OCR
- Người dùng báo không upload được CV thật. Tái hiện đúng file: PDF ảnh 1 trang, khoảng 539 KiB, không có text-layer; API đang chạy trả **422 "Chưa hỗ trợ OCR"**. Root cause runtime: container API/web vẫn bản **09/11**. Build image mới không tự thay container đang chạy; test mock/fixture trước đó chưa chứng minh luồng thực tế này.
- Sau build, đã chạy `docker compose --env-file .env -f infra/docker-compose.yml up -d --no-build --wait` với `JOBMATCH_ENABLE_OCR=1` trong process. Hiện cả API/web dùng image mới; `/health` trả model_loaded=true, ocr_enabled=true. `.env` không bị sửa; cờ được lưu trong cấu hình container, lần recreate sau muốn giữ OCR cần truyền lại hoặc tự đặt trong `.env`.
- Đúng file người dùng qua API Docker: **HTTP 200**, khoảng **3.3–3.7 s**, **3131 code points**, **62 spans**; browser tại `http://127.0.0.1:3000` upload thật, preview/highlight có warning OCR và chưa match tự động. JD Full-stack mẫu sau đó matched 8 kỹ năng mục tiêu, missing 0, score **0.6011** (cosine bị giảm bởi extra, gồm cả false positives; không phải đánh giá ứng viên).
- Thêm `/health.ocr_enabled` + header "OCR bật (cấu hình)"/"OCR tắt"/cảnh báo API cũ để không dùng "healthy model" làm bằng chứng OCR. Bổ sung regression mobile cho nhãn dài; đã sửa min-width/shrink để giữ viewport 320 px.
- Thêm `frontend/tests/document-live.spec.ts`: opt-in qua `JOBMATCH_SMOKE_DOCUMENT`, dùng **đúng file ngoài repo**, API thật, assert preview/no-auto-match/source spans/8 skill mục tiêu/navigation/warnings/reset/mobile; không gọi interview/Gemini. Production run **40 passed** gồm case này. Ảnh và dữ liệu trung gian chỉ ở temp, không đưa PDF hoặc text CV cá nhân vào repo.
- **Giới hạn còn thấy trên chính CV này:** OCR nhầm `HTML5→HTMLS`, `CSS3→C553`; NER bắt sai cả heading/tên riêng và một số mảnh URL trên CV tiếng Anh. 200/3131 ký tự/62 highlights là bằng chứng luồng chạy được, **không** phải chứng minh text đầy đủ hay skill chính xác. User vẫn phải preview và sửa text/chip; không sửa matcher/nhét dictionary hay đổi model để che lỗi.

### Còn lại
- OCR local/Docker checkpoint đã xác minh cả file người dùng; chưa có OCR/NER benchmark trên bộ CV đại diện, chất lượng lỗi nêu trên vẫn là limitation.
- Commit/push đã được người dùng duyệt ngày 29/11; deploy Railway/Vercel chưa thực hiện và không nằm trong lượt commit/push này. Evidence snippets optional pending; `/infer-skills` chỉ sau deploy, recruiter có điều kiện; chưa làm video demo/CV.
- Không gọi Gemini thật trong lần này; kết quả live gần nhất vẫn 08/11.

## Rà soát trước commit/push — 2026-11-29

- Người dùng đã duyệt commit/push phần hiện tại; không tự deploy Railway/Vercel hoặc triển khai `/infer-skills` trong lượt này.
- Git đã fetch `origin`; commit tuần 7 `d98ce28` chưa push sẽ đi cùng checkpoint frontend/PDF/OCR/Docker. Các file root báo deleted là phần chuyển sang `backend/`, không phải bỏ backend hoặc bộ test.
- Rà soát file chuẩn bị đưa lên và commit chưa push không thấy credential theo các mẫu đã quét. `.env`, weights, cấu hình editor/agent, ghi chú cá nhân và Playwright outputs vẫn được gitignore; không đưa CV cá nhân vào repo. Quét mẫu không phải bảo đảm phát hiện mọi secret.
- Kiểm chứng lại: Windows **166 passed, 4 skipped** (OCR thật opt-in); Linux Docker **170 passed** với `--network none`, mã nguồn mount read-only, đủ `vie`/`eng` và font fixture. Còn một cảnh báo deprecation TestClient trên Windows.
- Chromium dev và production Docker: mỗi lượt **39 passed, 1 skipped**; không chạy lại smoke CV cá nhân hoặc gọi Gemini thật. Lần **40 passed** với CV thật ở checkpoint trước vẫn là bằng chứng riêng, không gộp vào lượt mới.
- Ruff, TypeScript, ESLint và production build đều đạt; build chạy sau khi dev Playwright đã kết thúc để không dùng chung `.next`. `npm audit` báo **0 known vulnerabilities**. Kết quả CI GitHub phải xem workflow run, không suy ra từ các kiểm tra local.

## Chuẩn bị production — 2026-11-29 (sau push `7ebe4bd`)

### Đã làm
- `d98ce28` + `7ebe4bd` đã push; CI run `46242076018` đã completed/success. Kết quả đó thuộc checkpoint trước, không chứng nhận thay đổi chưa push ở mục này.
- Docker API có stage stdlib tự tải ONNX/tokenizer từ release v1.0.0, verify **cả hai SHA-256**, chỉ xuất 6 file allowlist; không dùng weights local. Context loại `models/`, `.env` và file riêng. Dùng layer cache chuẩn thay cache mount phụ thuộc service ID Railway; giữ timeout/retry và cả ONNX/PyTorch adapters.
- `python -m app.serve` dùng `PORT`, một worker; thêm `/ready` trả 503 khi startup model lỗi. `/health` vẫn là liveness 200, không tự khởi tạo/retry model mỗi lần probe.
- CORS là danh sách exact origins; production mặc định không origin, không wildcard, public origin yêu cầu HTTPS. Compose truyền rõ local origins.
- Middleware ASGI giới hạn body trước parse (64 KiB match/interview, 5 MiB + 64 KiB extraction), deadline nhận body 30 s, hai POST đang chạy, tối đa một document/một interview. Production thêm quota rolling-minute toàn process 120 và interview 6; 429/503 có Retry-After. Có test stream thiếu/khai sai Content-Length, timeout/disconnect/error/cancel cleanup, CORS trên error và không tin X-Forwarded-For để tính quota.
- Cache tokenize NER có lock, FIFO 8192 entry ngắn; không giữ word quá 64 subwords. Không đổi tokenization, windows, logits, normalizer hay matcher.
- UI phân biệt 503 busy với thiếu key; thêm hai regression 503/429. CI chuẩn bị weights qua script verify checksum chung.
- `docs/DEPLOYMENT.md` có runbook Railway root `/`, Dockerfile path, `/ready`, secrets/CORS/Vercel/memory và smoke. Không thêm legacy railway.toml do docs hiện đánh dấu deprecated. `scripts/smoke_deployment.py` mặc định chỉ dữ liệu giả, Gemini phải opt-in `--interview` riêng.

### Kiểm chứng mới
| Kiểm tra | Kết quả |
|---|---|
| Windows | **222 passed, 4 OCR skipped**, còn TestClient deprecation warning |
| API image mới, `--network none`, source/tests/scripts read-only, 2 GiB/2 CPU | **226 passed**, gồm Tesseract/model thật và font có sẵn trong image |
| Chromium dev | **41 passed, 1 skipped** |
| Production Docker riêng | **42 passed** = 41 mock + 1 browser API/OCR/model thật với PNG tổng hợp, không CV cá nhân/Gemini |
| Ruff / TypeScript / ESLint / Docker API+web builds | Đạt |
| CLI smoke stack mới | Ready, CORS allow/reject, 2 NER request song song, score 1.0 cho cùng list, PNG/JPEG/PDF scan thật; **4.05 s**, không Gemini |
| Runtime port/resource | API `PORT=8765` qua host `18000`, web `18001`; đều healthy, API cap 2 GiB/2 CPU, web 512 MiB/1 CPU, không OOM |

API sau smoke khoảng **847 MiB** theo Docker stats, cgroup peak **1017 MiB** (cách tính khác, gồm cache/kernel); web khoảng **36 MiB**. Image khoảng **1.08 GB API / 97 MB web**. Đây là số cho fixture tổng hợp, không phải peak CV xấu nhất/benchmark tải. Chưa chọn gói chỉ từ số idle; cần headroom và ngân sách được duyệt.

### Ranh giới và bước tiếp
- Người dùng chọn **chốt ngân sách trước**: không tạo dịch vụ/chi phí cloud, không đăng nhập/copy key sang provider. Runbook không phải xác nhận đã deploy.
- Đợt này **chưa commit/push**; CI xanh nêu trên chỉ thuộc `7ebe4bd`. Không gọi Gemini thật, không dùng lại CV riêng; không sửa `.env`.
- Dùng stack kiểm thử riêng; localhost Compose cũ `3000/8000` vẫn healthy và **chưa được thay bằng image production-prep**. Không dùng localhost đó làm bằng chứng cho thay đổi mới.
- Hai container production-prep tạm đã được dọn sau kiểm thử; giữ image tag `jobmatch-api:production-prep` / `jobmatch-web:production-prep` để tái kiểm. Không dừng container demo cũ.
- Quota theo process, không authentication/distributed limiter hay trần tiền; cần một worker/replica, provider quota và ngân sách. Giới hạn parser không phải sandbox hoàn chỉnh. Chốt tài khoản/trần chi phí → triển khai và smoke hosted → mới đến `/infer-skills`.

## Tiếp tục sau giới hạn phiên chat — Vercel free-first, 2026-11-29

- Đọc lại working tree: bản sửa mock cùng domain và Dockerfile đã được lưu trước khi phiên bị ngắt. Mock chỉ bắt endpoint API cụ thể, không bắt trang/chunk; frontend Docker mặc định API `/` và upload 4 MiB. Compose/local giữ cấu hình riêng 5 MiB. Không ghi đè các thay đổi production-prep đang có.
- Tăng độ chặt của `backend/tests/test_vercel_config.py`: kiểm tra cả hai `NEXT_PUBLIC_*` được truyền từ ARG sang ENV trong builder, trước `npm run build`; không chỉ kiểm tra chuỗi default có trong file.
- Windows backend **225 passed / 4 OCR skipped**; Vercel config sau sửa test **3 passed**. Ruff/ESLint/typecheck sạch, build production cùng domain đạt.
- Chromium **42 passed / 1 live skipped** ở mỗi cấu hình: dev cùng domain + 4 MiB, production `next start` cùng domain + 4 MiB, dev API localhost khác origin + 5 MiB. Không gộp thành bằng chứng API/OCR thật; toàn bộ 42 test dùng mock.
- Docker Linux engine không kết nối được; chưa build/retest Docker hoặc kiểm cold start/OCR ở 2 GiB/1 CPU. Production server test cổng 3101 đã được dừng; không dừng container demo cũ hay sửa `.env`.
- Đọc lại tài liệu Vercel Registry: phí công bố **$0.10/GB**, size tính từ compressed layers/config; chưa xác nhận miễn phí storage, chu kỳ tính phí hay retention ở tài khoản thực. Không suy ra phí tháng từ image size local. **Chưa commit/push image/deploy/login cloud**, không gọi Gemini hoặc dùng CV riêng. Bước tiếp: bật Docker để kiểm local; giải quyết chi phí/chọn host được duyệt trước mọi remote push/deploy.

## Docker đã mở — kiểm Vercel candidate local, 2026-11-29

- Build `jobmatch-api:vercel-prep` và `jobmatch-web:vercel-prep` thành công; API dùng cache model/dependency, web rebuild bundle `/`/4 MiB. Không gọi đây là lượt tải model sạch mới.
- Linux offline `--network none`, mounts read-only, **2 GiB/1 CPU**, không swap: **229 passed**, gồm model/OCR thật. Font fixture là Arial từ host mount read-only vào path DejaVu mà test tìm; không sửa image để cài font test.
- Stack tạm riêng: API `PORT=8765`, OCR bật, CORS rỗng, không Gemini key, **2 GiB/1 CPU**; web `PORT=8000`, 512 MiB/1 CPU; Nginx proxy host18001, body cap 4,500,000 byte. Demo cũ 3000/8000 không đổi. Proxy local không phải router Vercel.
- Start-to-ready **10.74 s** gồm overhead Docker/probe, warm host caches và host còn chạy test song song; không phải hosted cold start. CLI smoke qua proxy **6.39 s**, 2 NER song song + score1.0 + PNG/JPEG/PDF scan thật, không Gemini.
- Chromium production/proxy **43 passed** = 42 mock + 1 PNG tổng hợp/OCR/NER/match/session/navigation/mobile thật. Body vượt proxy cap trả413; origin không liên quan trả400, không CORS allow header. API/web healthy và non-root.
- API sau test `docker stats` **1.244 GiB**, cgrouppeak **1,648,021,504 bytes (~1.535 GiB)**, memory.events max/OOM/OOMkill0. Web~50MiB, proxy~15MiB. Peak cao hơn lượt2CPU trước; 2GiB chỉ đã đủ fixture này, không bảo đảm worst-case/hosted scale-out.
- Dọn đúng ba container/network test vừa tạo sau kiểm chứng, giữ image tag local; không dừng demo/Redis cũ. **Chưa commit/push/deploy**, không cloud login, không sửa `.env`, không Gemini/CV riêng. Blocker còn lại: xác nhận/duyệt phí registry hoặc chọn host đáp ứng miễn phí, rồi mới hosted smoke.

## Ràng buộc ngân sách mới — chỉ miễn phí, 2026-11-29

- User xác nhận **cần miễn phí**, không phải chỉ ưu tiên free-first. Không triển khai Vercel Container Registry có phí storage, không dùng paid plan/trial-credit-only làm phương án lâu dài. Giữ candidate/config cũ làm lịch sử, chưa tự xoá hoặc deploy.
- Tái đọc docs chính thức: Render Free 512MB không phù hợp API peak~1.535GiB; Hugging Face Docker/Gradio compute yêu cầu paid subscription để tạo (ZeroGPU Gradio ngoại lệ không thay thế Docker API hiện tại).
- Các lựa chọn cần user quyết: demo trên máy cá nhân qua Cloudflare Quick Tunnel (không phí hosting, máy phải bật, URL tạm/no uptime guarantee, cần duyệt trước khi public); hoặc Oracle Always Free A1 ARM (docs hiện 2OCPU/12GB tổng, có quota/capacity/reclaim, cần kiểm tài khoản và build/test ARM riêng). Chưa tạo tunnel, cloud account hay tài nguyên, chưa kiểm ARM. Không coi điện/mạng máy cá nhân là bằng0.

## Chọn cloud độc lập — OCI Always Free A1, 2026-11-30

- User chọn cloud không phụ thuộc máy cá nhân, với yêu cầu không mất phí. OCI docs xác nhận allowance A1 tối đa 2 OCPU + 12 GB theo 1500 OCPU-hours/9000 GB-hours tháng, chỉ home region; signup thường yêu cầu điện thoại/thẻ, Oracle nói thẻ không charge trừ khi upgrade; không upgrade/không dùng paid trial. OCI có thể reclaim instance nếu đồng thời dưới ngưỡng CPU/network/memory trong 7 ngày; capacity A1 trong region không bảo đảm.
- Render Free 512 MB vẫn không đủ; Hugging Face compute Docker cần paid subscription để tạo. Vercel Registry bị loại vì phí storage.
- Package index metadata có ARM64 CPython 3.12 wheels cho Torch CPU, ONNX Runtime và PyMuPDF. Đây không chứng minh app runtime trên ARM.
- Thử Buildx ARM64 local dừng trước khi chạy build step (`exec format error`); builder chỉ advertises linux/amd64, chưa có ARM emulation. Đây là thiếu QEMU/binfmt trên Docker Desktop, không phải lỗi app. Không cài binfmt privileged vào Docker Desktop khi chưa hỏi; native build/test cần trên OCI sau khi user account sẵn.
- Chưa có OCI account/VM; không tạo cloud resource, không nâng plan, chuyển credential, push/deploy. Bước cần user: tự đăng ký/kích hoạt OCI Free account nếu chưa có (không upgrade), kiểm Console báo Always Free và home region; sau đó native build/229 tests/smoke trên đúng quota trước public URL. Cần chốt tên miền/TLS miễn phí cho upload CV trước khi mở public.


## Gỡ Vercel & chuẩn bị stack OCI Always Free A1 + Caddy — 2026-12-03

- Theo xác nhận của người dùng: gỡ bỏ hoàn toàn `vercel.json` và `backend/tests/test_vercel_config.py`; khôi phục mặc định upload 5 MiB (`5242880`) trên `frontend/Dockerfile` (giữ `NEXT_PUBLIC_API_URL=/` cho reverse proxy same-origin) và cập nhật CI job `web` + các file `.env*.example`.
- Tạo stack triển khai công khai miễn phí: `infra/Caddyfile` (tự cấp HTTPS Let's Encrypt cho `{$JOBMATCH_DOMAIN}`, giới hạn body 6 MB, route toàn bộ endpoint FastAPI sang `api:8000` và phần còn lại sang `web:3000`, thêm security headers) + `infra/docker-compose.prod.yml` (chỉ mở cổng 80/443 của Caddy, không mở 8000/3000 ra ngoài, `JOBMATCH_ENV=production`, `mem_limit` 4g/512m/256m).
- Thêm `backend/tests/test_prod_deploy_config.py` kiểm hợp đồng route Caddyfile, compose production và build args của `frontend/Dockerfile`.
- Viết lại `docs/DEPLOYMENT.md` thành hướng dẫn triển khai sạch từng bước cho **OCI Always Free A1 + Caddy HTTPS** (dùng `<IP>.sslip.io` hoặc domain riêng), bỏ toàn bộ phần Vercel Services cũ; đồng bộ `README.md`, `frontend/README.md`, `PROJECT_PLAN.md`.
- Chưa commit/push và chưa tạo tài khoản/VM OCI (cần người dùng tự đăng ký/tạo VM Always Free rồi deploy từ repo).
