"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ApiError, extractDocumentSkills, extractSkills, matchSkills } from "@/lib/api";
import { clearSession, loadSession, saveSession } from "@/lib/store";
import { MAX_TEXT_CODEPOINTS, type ExtractResponse, type MatchResponse, type SkillSpan } from "@/lib/types";
import { PdfDropzone, documentSelectionError } from "./PdfDropzone";
import { SkillHighlight } from "./SkillHighlight";
import { ProgressLog, type ProgressStep } from "./ProgressLog";
import { Card, Skeleton } from "./Card";
import { GapPanel } from "./GapPanel";
import { ScoreCard } from "./ScoreCard";
import { SkillChips } from "./SkillChips";

const SAMPLE_CV = `Ứng tuyển Backend Developer.

Kinh nghiệm:
- Ví điện tử (2023-2025): API thanh toán bằng Python và FastAPI, dữ liệu trên PostgreSQL, triển khai Docker và Kubernetes.
- Chat nội bộ: Redis cache, WebSocket realtime, CI/CD với GitHub Actions.
- Tối ưu truy vấn SQL, viết test bằng pytest.`;

const SAMPLE_JD = `Tuyển Backend Developer (fintech).
Bắt buộc: Python, FastAPI, PostgreSQL, Docker, Kubernetes, Redis, CI/CD, SQL, pytest.
Điểm cộng: từng làm ví điện tử, hiểu bảo mật thanh toán.`;

const TEXTAREA =
  "min-h-40 w-full resize-y rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm leading-6 text-slate-800 outline-none focus:border-indigo-400 focus:bg-white";

type Phase = "idle" | "uploading" | "extracting" | "matching" | "done" | "error";
type DocumentCache = { text: string; filename: string; extraction: ExtractResponse };

function lengthError(text: string, label: string) {
  const count = Array.from(text).length;
  return count > MAX_TEXT_CODEPOINTS
    ? `${label} có ${count} ký tự, vượt giới hạn 8000 ký tự. Vui lòng rút gọn; nội dung không bị cắt tự động.`
    : "";
}

function toMessage(error: unknown) {
  if (error instanceof ApiError) return error.message;
  return "Lỗi không xác định khi gọi API.";
}

export function Analyzer() {
  const [cvText, setCvText] = useState(SAMPLE_CV);
  const [jdText, setJdText] = useState(SAMPLE_JD);
  const [cvSkills, setCvSkills] = useState<string[]>([]);
  const [jdSkills, setJdSkills] = useState<string[]>([]);
  const [match, setMatch] = useState<MatchResponse | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState("");
  const [modelInfo, setModelInfo] = useState("");
  const [extracted, setExtracted] = useState(false);
  const [cvSpans, setCvSpans] = useState<SkillSpan[]>([]);
  const [cvWarnings, setCvWarnings] = useState<string[]>([]);
  const [jdSpans, setJdSpans] = useState<SkillSpan[]>([]);
  const [documentCache, setDocumentCache] = useState<DocumentCache | null>(null);
  const [steps, setSteps] = useState<ProgressStep[]>([]);
  const version = useRef(0);
  const pending = useRef(false);

  useEffect(() => {
    const session = loadSession();
    if (session) {
      setCvText(session.cvText);
      setJdText(session.jdText);
      setCvSkills(session.cvSkills);
      setJdSkills(session.jdSkills);
      setMatch(session.match);
      setCvSpans(session.cvSpans);
      setCvWarnings(session.cvWarnings);
      setJdSpans(session.jdSpans);
      setExtracted(true);
      setPhase("done");
    }
    return () => {
      version.current += 1;
      pending.current = false;
    };
  }, []);

  const busy = phase === "uploading" || phase === "extracting" || phase === "matching";
  const cvLengthError = lengthError(cvText, "CV");
  const jdLengthError = lengthError(jdText, "Tin tuyển dụng");
  const currentDocument = documentCache?.text === cvText ? documentCache : null;

  function updateStep(requestVersion: number, id: string, status: ProgressStep["status"]) {
    if (version.current !== requestVersion) return;
    setSteps((previous) => previous.map((step) => step.id === id ? { ...step, status } : step));
  }

  function invalidateMatch() {
    version.current += 1;
    pending.current = false;
    clearSession();
    setMatch(null);
    setError("");
    setPhase("idle");
    setSteps([]);
    return version.current;
  }

  function clearAnalysis(clearCv = false) {
    invalidateMatch();
    setCvSkills([]);
    setJdSkills([]);
    setJdSpans([]);
    setExtracted(false);
    setModelInfo("");
    if (clearCv) {
      setCvSpans([]);
      setDocumentCache(null);
      setCvWarnings([]);
    }
  }

  async function uploadDocument(files: File[]) {
    // Every selection (even an invalid one) revokes old scores and pending work.
    clearAnalysis(true);
    const requestVersion = version.current;
    const selectionError = documentSelectionError(files);
    setSteps([
      { id: "document", label: "Đọc tài liệu + bóc kỹ năng CV (một yêu cầu)", status: selectionError ? "skipped" : "working" },
    ]);
    if (selectionError) {
      setError(selectionError);
      setPhase("error");
      return;
    }
    pending.current = true;
    setPhase("uploading");
    try {
      const extraction = await extractDocumentSkills(files[0]);
      if (version.current !== requestVersion) return;
      setCvText(extraction.text);
      setCvWarnings(extraction.warnings);
      setCvSpans(extraction.spans);
      setDocumentCache({ text: extraction.text, filename: files[0].name, extraction });
      updateStep(requestVersion, "document", "done");
      // Preview only: no /match, no editable chips or interview session yet.
      setPhase("idle");
    } catch (caught) {
      if (version.current !== requestVersion) return;
      setError(`${toMessage(caught)} Nội dung CV trước đó được giữ nguyên; chưa có điểm phân tích hợp lệ.`);
      updateStep(requestVersion, "document", "error");
      setPhase("error");
    } finally {
      if (version.current === requestVersion) pending.current = false;
    }
  }

  async function analyse() {
    if (pending.current) return;
    clearAnalysis();
    if (!currentDocument) setCvSpans([]);
    const requestVersion = version.current;
    const inputError = cvLengthError || jdLengthError || (!jdText.trim()
      ? "Tin tuyển dụng đang trống — /match cần ít nhất một kỹ năng JD." : "");
    if (inputError) {
      setError(inputError);
      setPhase("error");
      return;
    }
    pending.current = true;
    setPhase("extracting");
    setSteps([
      { id: "cv", label: currentDocument ? "Kỹ năng CV — dùng lại kết quả tài liệu cho đúng văn bản" : cvText.trim() ? "Bóc kỹ năng CV" : "Bóc kỹ năng CV — CV trống", status: currentDocument ? "done" : cvText.trim() ? "working" : "skipped" },
      { id: "jd", label: "Bóc kỹ năng JD", status: "working" },
      { id: "match", label: "Tính gap qua /match", status: "waiting" },
    ]);
    let matching = false;
    async function extract(text: string, side: "cv" | "jd") {
      try {
        const response = await extractSkills(text);
        if (version.current === requestVersion) {
          (side === "cv" ? setCvSpans : setJdSpans)(response.spans);
          updateStep(requestVersion, side, "done");
        }
        return response;
      } catch (caught) {
        updateStep(requestVersion, side, "error");
        throw caught;
      }
    }
    try {
      // Track each actual response independently; do not call an in-flight step failed.
      const [cvResult, jdResult] = await Promise.allSettled([
        currentDocument ? Promise.resolve(currentDocument.extraction)
          : cvText.trim() ? extract(cvText, "cv") : Promise.resolve(null),
        extract(jdText, "jd"),
      ]);
      if (version.current !== requestVersion) return;
      if (cvResult.status === "rejected") throw cvResult.reason;
      if (jdResult.status === "rejected") throw jdResult.reason;
      const cv = cvResult.value;
      const jd = jdResult.value;
      const nextCvSkills = cv?.skills ?? [];
      setCvSkills(nextCvSkills);
      setJdSkills(jd.skills);
      setExtracted(true);
      setModelInfo(
        `${jd.backend} · NER ${((currentDocument ? 0 : cv?.latency_ms ?? 0) + jd.latency_ms).toFixed(1)} ms${currentDocument ? " (CV dùng bộ nhớ đệm tài liệu)" : ""} · ${jd.model}`,
      );
      if (!jd.skills.length) {
        setError("Chưa có kỹ năng JD — hãy thêm ít nhất một kỹ năng bên dưới để tính điểm.");
        updateStep(requestVersion, "match", "skipped");
        setPhase("error");
        return;
      }

      matching = true;
      setPhase("matching");
      updateStep(requestVersion, "match", "working");
      const result = await matchSkills(nextCvSkills, jd.skills);
      if (version.current !== requestVersion) return;
      setMatch(result);
      saveSession({
        cvText,
        jdText,
        cvWarnings,
        cvSpans: cv?.spans ?? [],
        jdSpans: jd.spans,
        cvSkills: nextCvSkills,
        jdSkills: jd.skills,
        missingSkills: result.missing,
        match: result,
      });
      updateStep(requestVersion, "match", "done");
      setPhase("done");
    } catch (caught) {
      if (version.current !== requestVersion) return;
      setError(toMessage(caught));
      updateStep(requestVersion, "match", matching ? "error" : "skipped");
      setPhase("error");
    } finally {
      if (version.current === requestVersion) pending.current = false;
    }
  }

  async function rematch(nextCvSkills: string[], nextJdSkills: string[]) {
    if (pending.current) return;
    const requestVersion = invalidateMatch();
    setCvSkills(nextCvSkills);
    setJdSkills(nextJdSkills);
    setSteps([{ id: "match", label: "Tính lại gap qua /match", status: "waiting" }]);
    if (cvLengthError || jdLengthError || !jdText.trim() || !nextJdSkills.length) {
      updateStep(requestVersion, "match", "skipped");
      setError(cvLengthError || jdLengthError || "Thêm ít nhất một kỹ năng JD để tính lại điểm.");
      setPhase("error");
      return;
    }
    pending.current = true;
    setPhase("matching");
    updateStep(requestVersion, "match", "working");
    try {
      const result = await matchSkills(nextCvSkills, nextJdSkills);
      if (version.current !== requestVersion) return;
      setMatch(result);
      saveSession({
        cvText,
        jdText,
        cvWarnings,
        cvSkills: nextCvSkills,
        jdSkills: nextJdSkills,
        cvSpans,
        jdSpans,
        missingSkills: result.missing,
        match: result,
      });
      updateStep(requestVersion, "match", "done");
      setPhase("done");
    } catch (caught) {
      if (version.current !== requestVersion) return;
      setError(toMessage(caught));
      updateStep(requestVersion, "match", "error");
      setPhase("error");
    } finally {
      if (version.current === requestVersion) pending.current = false;
    }
  }

  function addSkill(target: "cv" | "jd", skill: string) {
    if (pending.current) return;
    const value = skill.trim();
    const skills = target === "cv" ? cvSkills : jdSkills;
    if (!value || skills.some((item) => item.toLowerCase() === value.toLowerCase())) return;
    void rematch(
      target === "cv" ? [...cvSkills, value] : cvSkills,
      target === "jd" ? [...jdSkills, value] : jdSkills,
    );
  }

  function reset() {
    clearAnalysis(true);
    setCvText("");
    setJdText("");
  }

  return (
    <div className="grid min-w-0 gap-4 lg:grid-cols-2">
      <div className="flex min-w-0 flex-col gap-4">
        <Card title="CV của bạn" subtitle={`${Array.from(cvText).length} / 8000 ký tự`}>
          <PdfDropzone onFiles={(files) => void uploadDocument(files)} busy={phase === "uploading"} />
          {currentDocument ? (
            <div className="mb-3 space-y-2 text-xs text-slate-600">
              <p className="break-words">{currentDocument.filename} · {currentDocument.extraction.page_count} trang</p>
              <p>Kiểm tra thứ tự và nội dung văn bản bên dưới, nhất là kết quả OCR; sửa nếu cần rồi bấm Phân tích gap.</p>
            </div>
          ) : null}
          {cvWarnings.map((warning, index) => (
            <p key={index} className="mb-2 rounded border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900">{warning}</p>
          ))}
          <textarea
            className={TEXTAREA}
            value={cvText}
            onChange={(event) => {
              clearAnalysis(true);
              setCvText(event.target.value);
            }}
            aria-label="Nội dung CV"
            spellCheck={false}
          />
          {cvLengthError ? <p className="mt-2 text-xs text-rose-700">{cvLengthError}</p> : null}
          {cvSpans.length > 0 ? <SkillHighlight text={cvText} spans={cvSpans} label="Kỹ năng trong CV gốc" /> : null}
        </Card>

        <Card title="Tin tuyển dụng" subtitle={`${Array.from(jdText).length} / 8000 ký tự`}>
          <textarea
            className={TEXTAREA}
            value={jdText}
            onChange={(event) => {
              if (phase !== "uploading") clearAnalysis();
              setJdText(event.target.value);
            }}
            aria-label="Nội dung tin tuyển dụng"
            spellCheck={false}
          />
          {jdLengthError ? <p className="mt-2 text-xs text-rose-700">{jdLengthError}</p> : null}
          {jdSpans.length > 0 ? <SkillHighlight text={jdText} spans={jdSpans} label="Kỹ năng trong JD gốc" /> : null}
        </Card>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void analyse()}
            disabled={busy}
            className="h-9 rounded-lg bg-indigo-600 px-4 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            {phase === "uploading"
              ? "Đang đọc tài liệu…"
              : phase === "extracting"
              ? "Đang bóc kỹ năng…"
              : phase === "matching"
                ? "Đang tính gap…"
                : "Phân tích gap"}
          </button>
          <button
            type="button"
            onClick={reset}
            className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-600 hover:bg-slate-50"
          >
            Xoá
          </button>
          {modelInfo ? <p className="text-xs text-slate-500">{modelInfo}</p> : null}
        </div>

        {steps.length > 0 ? <ProgressLog steps={steps} /> : null}

        {error ? (
          <div
            role="alert"
            className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800"
          >
            {error}
          </div>
        ) : null}
      </div>

      <div className="flex min-w-0 flex-col gap-4">
        {busy && !match ? (
          <Card
            title={phase === "uploading" ? "Đang đọc tài liệu CV" : "Đang phân tích"}
            subtitle={phase === "uploading" ? "Chỉ đọc text và kỹ năng; chưa tính điểm" : "/extract-skills → /match"}
          >
            <Skeleton lines={4} />
          </Card>
        ) : null}

        <ScoreCard match={match} />

        <Card
          title="Kỹ năng model bóc được"
          subtitle="POST /extract-skills"
          footer="Model bỏ sót kỹ năng nào thì gõ thêm vào ô bên dưới — gap và điểm tính lại bằng /match, không phải tính ở trình duyệt."
        >
          {!extracted ? (
            <p className="text-xs text-slate-500">Kiểm tra nội dung CV/JD rồi bấm Phân tích gap để xem và chỉnh sửa danh sách kỹ năng.</p>
          ) : (
            <div className="space-y-4">
              <div>
                <div className="mb-2 flex items-baseline justify-between text-xs text-slate-500">
                  <span>CV — sửa được</span>
                  <span className="tabular-nums">{cvSkills.length}</span>
                </div>
                <SkillChips
                  items={cvSkills}
                  label="CV"
                  disabled={busy}
                  onRemove={(skill) =>
                    void rematch(cvSkills.filter((item) => item !== skill), jdSkills)
                  }
                  onAdd={(skill) => addSkill("cv", skill)}
                />
              </div>
              <div>
                <div className="mb-2 flex items-baseline justify-between text-xs text-slate-500">
                  <span>JD — sửa được</span>
                  <span className="tabular-nums">{jdSkills.length}</span>
                </div>
                <SkillChips
                  items={jdSkills}
                  label="JD"
                  disabled={busy}
                  onRemove={(skill) =>
                    void rematch(cvSkills, jdSkills.filter((item) => item !== skill))
                  }
                  onAdd={(skill) => addSkill("jd", skill)}
                />
              </div>
            </div>
          )}
        </Card>

        {match ? <GapPanel match={match} /> : null}

        <Card title="Luyện phỏng vấn" subtitle="POST /interview-prep">
          <p className="text-xs text-slate-500">
            Gemini chỉ nhận danh sách kỹ năng — nó không đọc được CV của bạn.
          </p>
          {match && phase === "done" && jdText.trim() && jdSkills.length > 0 ? (
            <Link
              href="/interview"
              className="mt-3 inline-flex h-9 items-center rounded-lg border border-indigo-200 bg-indigo-50 px-4 text-sm font-medium text-indigo-700 hover:bg-indigo-100"
            >
              {match.missing_count === 0
                ? "Luyện theo kỹ năng JD"
                : `Sinh câu hỏi từ ${match.missing_count} kỹ năng thiếu`}
            </Link>
          ) : (
            <p className="mt-3 text-xs text-slate-400">
              Phân tích CV + JD trước để mở phần luyện phỏng vấn.
            </p>
          )}
        </Card>
      </div>
    </div>
  );
}
