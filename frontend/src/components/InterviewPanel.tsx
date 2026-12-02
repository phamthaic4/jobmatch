"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ApiError, interviewPrep } from "@/lib/api";
import { loadSession, type Session } from "@/lib/store";
import type { InterviewResponse } from "@/lib/types";
import { Card, Skeleton } from "./Card";
import { SkillChips } from "./SkillChips";
import { ProgressLog } from "./ProgressLog";

const LEVEL: Record<InterviewResponse["questions"][number]["difficulty"], string> = {
  basic: "border-slate-200 bg-slate-50 text-slate-600",
  intermediate: "border-indigo-200 bg-indigo-50 text-indigo-700",
  advanced: "border-violet-200 bg-violet-50 text-violet-700",
};

type Phase = "idle" | "working" | "done" | "error";

export function InterviewPanel() {
  const [session, setSession] = useState<Session | null>(null);
  const [count, setCount] = useState(5);
  const [result, setResult] = useState<InterviewResponse | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState("");
  const [noKey, setNoKey] = useState(false);
  const version = useRef(0);
  const pending = useRef(false);

  useEffect(() => {
    setSession(loadSession());
    return () => {
      version.current += 1;
      pending.current = false;
    };
  }, []);

  const ready = Boolean(session?.jdSkills.length);

  async function generate() {
    if (!session || !ready || pending.current) return;
    const requestVersion = ++version.current;
    pending.current = true;
    setResult(null);
    setPhase("working");
    setError("");
    setNoKey(false);
    try {
      const response = await interviewPrep(session.cvSkills, session.jdSkills, count);
      if (version.current !== requestVersion) return;
      setResult(response);
      setPhase("done");
    } catch (caught) {
      if (version.current !== requestVersion) return;
      const apiError = caught instanceof ApiError ? caught : null;
      setNoKey(apiError?.status === 503 && apiError.message.includes("GOOGLE_API_KEY"));
      setError(
        apiError ? apiError.message : "Lỗi không xác định khi gọi /interview-prep.",
      );
      setPhase("error");
    } finally {
      if (version.current === requestVersion) pending.current = false;
    }
  }

  if (!ready) {
    return (
      <Card title="Luyện phỏng vấn" subtitle="POST /interview-prep">
        <p className="text-xs text-slate-600">
          Chưa có kỹ năng nào được lưu. Chạy phân tích ở trang Analyzer trước — trang này
          dùng đúng danh sách kỹ năng (đã kể cả phần bạn tự sửa) mà <code>/match</code> vừa
          chấm.
        </p>
        <Link
          href="/"
          className="mt-3 inline-flex h-9 items-center rounded-lg bg-indigo-600 px-4 text-sm font-medium text-white hover:bg-indigo-700"
        >
          Về Analyzer
        </Link>
      </Card>
    );
  }

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <Card
        title="Đầu vào"
        subtitle="kỹ năng lấy từ lần phân tích gần nhất"
        footer="Backend tự tính lại gap khi gọi /interview-prep, nên phần này không bao giờ lệch với /match."
      >
        <div className="space-y-4">
          <div>
            <p className="mb-2 text-xs font-medium text-slate-700">Còn thiếu (theo /match)</p>
            <SkillChips
              items={session?.missingSkills ?? []}
              tone="missing"
              emptyText="CV phủ toàn bộ kỹ năng JD — câu hỏi sẽ kiểm tra độ sâu thay vì lấp gap."
            />
          </div>
          <div>
            <p className="mb-2 text-xs font-medium text-slate-700">Kỹ năng CV</p>
            <SkillChips items={session?.cvSkills ?? []} tone="matched" emptyText="(trống)" />
          </div>
          <div>
            <p className="mb-2 text-xs font-medium text-slate-700">Kỹ năng JD</p>
            <SkillChips items={session?.jdSkills ?? []} />
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-3">
          <label className="text-xs text-slate-600" htmlFor="jm-count">
            Số câu hỏi
          </label>
          <select
            id="jm-count"
            value={count}
            disabled={phase === "working"}
            onChange={(event) => {
              if (pending.current) return;
              version.current += 1;
              setCount(Number(event.target.value));
              setResult(null);
              setError("");
              setNoKey(false);
              setPhase("idle");
            }}
            className="h-9 rounded-lg border border-slate-200 bg-white px-2 text-sm"
          >
            {[1, 3, 5, 8, 10].map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => void generate()}
            disabled={phase === "working"}
            className="h-9 rounded-lg bg-indigo-600 px-4 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            {phase === "working" ? "Gemini đang viết…" : "Sinh câu hỏi"}
          </button>
        </div>

        <div className="mt-3">
          <ProgressLog steps={[{
            id: "interview",
            label: "Sinh câu hỏi phỏng vấn",
            status: phase === "working" ? "working" : phase === "idle" ? "waiting" : phase,
          }]} />
        </div>

        {error ? (
          <div
            role="alert"
            className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800"
          >
            <p>{error}</p>
            {noKey ? (
              <p className="mt-1 text-rose-700">
                Thêm <code>GOOGLE_API_KEY</code> vào <code>.env</code> ở thư mục gốc repo rồi
                khởi động lại uvicorn. Phần gap vẫn dùng bình thường vì <code>/match</code>{" "}
                không cần key.
              </p>
            ) : null}
          </div>
        ) : null}
      </Card>

      <Card
        title="Câu hỏi phỏng vấn"
        subtitle={
          result
            ? `${result.model} · ${(result.latency_ms / 1000).toFixed(1)} s`
            : "chưa sinh câu hỏi"
        }
        footer={
          result
            ? `Gemini tập trung vào: ${result.focus_skills.join(", ")}`
            : undefined
        }
      >
        {phase === "working" ? <Skeleton lines={5} /> : null}

        {!result && phase !== "working" ? (
          <p className="text-xs text-slate-500">
            Bấm <b>Sinh câu hỏi</b>. Mỗi câu kèm <i>why</i> — nhà tuyển dụng đang dò rủi ro
            gì.
          </p>
        ) : null}

        {result && phase !== "working" ? (
          <ol className="space-y-4">
            {result.questions.map((question, index) => (
              <li key={`${question.skill}-${index}`}>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded-full border border-indigo-200 bg-indigo-50 px-2.5 py-0.5 text-xs text-indigo-700">
                    {question.skill}
                  </span>
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-xs ${LEVEL[question.difficulty]}`}
                  >
                    {question.difficulty}
                  </span>
                </div>
                <p className="mt-1.5 text-sm leading-6 text-slate-800">{question.question}</p>
                <p className="mt-1 text-xs leading-5 text-slate-500">Vì sao hỏi: {question.why}</p>
              </li>
            ))}
          </ol>
        ) : null}
      </Card>
    </div>
  );
}
