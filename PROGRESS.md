# Progress Log — JobMatch

> Project 2 of the intern portfolio. Backend for the CV–JD skill gap analyzer.
> Model: [vietnamese-job-skill-ner](https://github.com/phamthaic4/vietnamese-job-skill-ner) (v1.0.0).

## Week 6 — 2026-10-21 (Backend skeleton + model integration)

### Done
- [x] Repo `jobmatch` (public) — <https://github.com/phamthaic4/jobmatch>
- [x] `app/config.py` — settings đọc từ env (`JOBMATCH_MODEL_BACKEND`, `JOBMATCH_MODEL_DIR`, …)
- [x] `app/schemas.py` — Pydantic v2 (`ExtractSkillsRequest` / `ExtractSkillsResponse` / `SkillSpan` / `HealthResponse`)
- [x] `app/services/ner_model.py` — **tự tải checkpoint từ release của Proj 1** (verify sha256) + inference 2 backend
- [x] `app/services/normalizer.py` — synonym map (`ReactJS`→`react`, `K8s`→`kubernetes`, `C++`→`c/c++`…)
- [x] `app/routers/skills.py` — `POST /extract-skills`
- [x] `app/main.py` — FastAPI app, `GET /health`, CORS, warm model lúc startup
- [x] `scripts/benchmark.py` + `scripts/profile_inference.py`
- [x] `tests/` — 28 test (normaliser unit + API end-to-end), ruff config trong `pyproject.toml`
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
- [ ] `app/prompts/interview.txt` — prompt template
- [ ] `.env` + error handling khi thiếu `GOOGLE_API_KEY`

## Week 7 — 2026-10-29 (Match + Gemini)

### Done
- [x] `app/services/matcher.py` — **hàm thuần**: `compare_skills()` → `MatchResult(matched, missing, extra, score, tfidf_cosine, overlap_ratio)`; `hybrid_score()` cho tuần 11
- [x] TF-IDF với `analyzer` riêng, **1 skill = 1 token** → `machine learning`, `c/c++`, `ci/cd` không bị tokenizer mặc định xé
- [x] `POST /match` — trả `score_breakdown` (2 thành phần + công thức) để điểm số giải thích được, không phải số magic
- [x] `app/services/gemini.py` — gọi Gemini **REST bằng httpx** (không SDK), `responseSchema` ép JSON, `thinkingBudget=0`, retry 429/5xx (3 lần, backoff mũ)
- [x] `app/prompts/interview.txt` — focus vào skill thiếu; CV đã phủ hết JD thì hỏi chính skill trong JD
- [x] `POST /interview-prep` — **tự tính lại gap** (client không gửi gap vào) → không bao giờ lệch với `/match`; thiếu key → **503**, Gemini lỗi → **502**
- [x] `app/config.py` — `GOOGLE_API_KEY`, `JOBMATCH_GEMINI_MODEL`, `JOBMATCH_GEMINI_TIMEOUT`; `/health` thêm `gemini_configured`
- [x] `tests/` — thêm **30 test** (17 matcher unit + 13 API): gap, synonym, thứ tự, rỗng, trùng, điểm, retry/502/503/malformed JSON
- [x] `ruff check` sạch · `pytest` **58/58 xanh**

### Kết quả đo được
| Hạng mục | Số |
|---|---|
| Test | 55 nhanh + 3 slow = **58 passed** |
| `/match` (thuần Python, không model) | **0.52 ms**/call (1000 lần, ~6 skill/bên) |
| Ví dụ thật (CV 6 vs JD 6) | score **0.5685** = 0.6 × 0.5031 + 0.4 × 0.6667 |
| Gemini live | **chưa đo** — test bằng `MockTransport`; ghi chú trong code: tắt thinking đưa 8.5 s → 3.6 s |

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
- Mất trên đường text → list: tên dự án/trách nhiệm, must-have vs nice-to-have, seniority, domain, provenance (liệt kê vs nhắc thoáng qua), câu gốc.

**Quyết định:** tuần 8 làm **chip skill editable** (bù recall, 0 chi phí AI); tuần 9 optional **evidence snippets** (`cv_text`/`jd_text` + câu quanh span, 2h, cắt được, bọc delimiter chống prompt injection); **không** làm section-aware parsing / full-LLM context. Chi tiết: `PROJECT_PLAN.md` §1b.

### Chưa làm
- [ ] Gọi Gemini thật 1 lần (có key trong `.env`) để đóng checkpoint "Gemini sinh câu hỏi thật"
- [ ] Commit + push tuần 7 (code + README + log này đang nằm ở working tree)

### Next week (Week 8) — frontend
- [ ] Scaffold `web/` — Next.js 15 + TS + Tailwind (Node 24 sẵn, chưa có pnpm)
- [ ] Layout 2 textarea CV/JD → gọi `/extract-skills`
- [ ] **Chip skill editable** (xoá/thêm) trước khi gọi `/match` — bù false-missing của NER
- [ ] Panel gap (matched / missing / extra) → gọi `/match`
- [ ] Panel interview prep → gọi `/interview-prep`
- [ ] Checkpoint: demo end-to-end localhost, đủ 4 panel
