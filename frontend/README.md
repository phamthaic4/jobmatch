# JobMatch — web

Next.js 15 (App Router) + TypeScript + Tailwind v4. The UI for the FastAPI service in
[`../backend/app`](../backend/app) — it contains no matching logic of its own.

```bash
npm ci
cp .env.local.example .env.local   # NEXT_PUBLIC_API_URL, default http://127.0.0.1:8000
npm run dev                        # http://127.0.0.1:3000
```

The API has to be running first (`uvicorn app.main:app --reload` from `backend/`). The
header pill reports `/health`; red means the browser could not complete the health
request (server, network, CORS or timeout), not necessarily that the server is stopped.

## Routes

| Route | Calls | What it shows |
|---|---|---|
| `/` | PDF/image/text `/extract-skills` → preview → `/match` | CV upload/drop + editable text, source highlights, OCR warnings, request progress, editable skill chips, score, gap |
| `/interview` | `/interview-prep` | 1–10 Gemini questions focused on the gap the server reported |

The two routes share one session in `localStorage` (`jobmatch.session.v1`) holding the CV/JD
text, source spans, PDF warnings, both skill lists and the gap — so the interview page asks about exactly the list
`/match` just scored.

## Rules that keep the UI honest

- **The browser never computes a gap or a score.** Every chip edit re-calls `/match`; every
  number on screen comes from `score_breakdown`. If the UI and the API could disagree about
  what is "missing", neither is trustworthy.
- **Chips are editable because NER recall is imperfect.** A skill mentioned inside a project
  bullet is sometimes missed, which would show up as a false gap. Adding it by hand costs
  nothing and `/match` normalises the input the same way it normalises model output, so
  `K8s` typed by hand still matches `kubernetes` from the job description.
- **Only the backend scores the skill lists.** Gemini currently receives lists, not the
  full CV/JD text, and generates questions rather than judging the candidate.
- **Changed input invalidates old results immediately.** Reset clears saved data; late
  responses cannot restore it. Both CV and JD chips remain editable even when empty.
- **Document upload is a preview, not a score.** One PDF/JPG/PNG up to 5 MiB / 8,000 code points (`NEXT_PUBLIC_MAX_DOCUMENT_BYTES` can lower the client cap if an upstream proxy has a smaller limit). PDF up to 20 pages, OCR images up to 16 million pixels. JPG/PNG and scanned pages require `JOBMATCH_ENABLE_OCR=1` plus Tesseract/vie/eng on the server. Review OCR text/order before analysis; image-only sections within readable PDF pages are not OCR'd.
- **Highlights are mentions, not proof of mastery.** They use Unicode code-point spans over exact source text, escape markup, and never invent spans for manual skills. Text edits clear stale evidence.
- **Progress reflects real requests.** Editing JD while PDF extraction runs preserves that CV request; reset, CV edit or file replacement invalidates it. No simulated percentage.
- **Storage is local, not private storage.** CV/JD text persists in this browser's
  `localStorage`; press **Xoá** to clear the session on shared devices.

## Layout

```
src/
├── app/            layout (sidebar + header), /, /interview
├── components/     Analyzer · ScoreCard · GapPanel · SkillChips · InterviewPanel · ApiStatus · Card
└── lib/            api.ts (fetch + ApiError) · types.ts (mirrors app/schemas.py) · store.ts (session)
```

`lib/types.ts` is a hand-written mirror of the Pydantic models — when you change
`../backend/app/schemas.py`, change it too.

## Checks

```bash
npm ci
npm run typecheck
npm run lint
npx playwright install chromium
npm run test:e2e
npm run build
```

CI job `web` in [`../.github/workflows/ci.yml`](../.github/workflows/ci.yml) is configured for lint,
typecheck, build and Playwright. See the [workflow runs](https://github.com/phamthaic4/jobmatch/actions/workflows/ci.yml) for hosted results; local checks are not proof of GitHub CI success.
All **41 mocked Chromium tests passed on dev and isolated production web Docker (2026-11-29)**, including busy/quota errors that must not be confused with a missing Gemini key. An additional opt-in test (`tests/document-live.spec.ts`) passed with a generated synthetic document against the new real API/OCR/model: **42 passed** production, no Gemini calls. Default dev runs skip this test (**41 passed, 1 skipped**). The earlier user-provided scanned-CV run was **40 passed** on the previous Compose checkpoint; that private CV was not reused for these changes.
They exercise navigation, storage, empty skills, PDF/image preview/edit/drop/cache, OCR errors,
MIME validation, Unicode highlights, request races, errors, timeout recovery and a real 320 px viewport.
The header distinguishes OCR configuration from model readiness and identifies legacy APIs without an OCR flag. It does not certify engine/language availability. Details and private-document smoke-test commands are in the root README. The test server uses
port 3100; set `PLAYWRIGHT_BASE_URL` to exercise an already running web server instead.
If its build-time API URL differs from `http://127.0.0.1:8000`, also set
`PLAYWRIGHT_API_URL` to that URL so regression requests remain mocked.
Do not build locally while a dev server is using the same `.next` directory.

## Dependencies

`npm audit` reports **0 known vulnerabilities** as of 2026-11-29.
Targeted overrides pin PostCSS 8.5.32 and typescript-estree's minimatch 11.0.5;
they do not require upgrading Next 15 to Next 16. Use Node 22 or newer.
