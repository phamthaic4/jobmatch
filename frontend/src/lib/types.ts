export type SkillSpan = { skill: string; start: number; end: number };

export const MAX_TEXT_CODEPOINTS = 8000;
export const MAX_PDF_BYTES = 5 * 1024 * 1024;
// Explicit deployment cap, independent of same-origin routing. Never raise the API limit.
const documentLimit = Number(process.env.NEXT_PUBLIC_MAX_DOCUMENT_BYTES ?? MAX_PDF_BYTES);
if (!Number.isSafeInteger(documentLimit) || documentLimit <= 0 || documentLimit > MAX_PDF_BYTES) {
  throw new Error("NEXT_PUBLIC_MAX_DOCUMENT_BYTES must be an integer from 1 to 5242880.");
}
export const MAX_DOCUMENT_BYTES = documentLimit;

/** Offsets from Python refer to Unicode code points, not UTF-16 units. */
export function validSpans(text: string, value: unknown): SkillSpan[] {
  if (!Array.isArray(value)) return [];
  const length = Array.from(text).length;
  const candidates = value.filter((span): span is SkillSpan =>
    typeof span === "object" && span !== null &&
    typeof span.skill === "string" && span.skill.trim().length > 0 &&
    Number.isInteger(span.start) && Number.isInteger(span.end) &&
    span.start >= 0 && span.end > span.start && span.end <= length,
  ).sort((a, b) => a.start - b.start || a.end - b.end);
  const accepted: SkillSpan[] = [];
  let end = 0;
  for (const span of candidates) {
    if (span.start < end) continue;
    accepted.push({ skill: span.skill, start: span.start, end: span.end });
    end = span.end;
  }
  return accepted;
}

export type ExtractResponse = {
  skills: string[];
  spans: SkillSpan[];
  count: number;
  latency_ms: number;
  model: string;
  backend: string;
  text: string;
  page_count: number | null;
  warnings: string[];
};

export type ScoreBreakdown = {
  tfidf_cosine: number;
  overlap_ratio: number;
  tfidf_weight: number;
  overlap_weight: number;
  formula: string;
};

export type MatchResponse = {
  matched: string[];
  missing: string[];
  extra: string[];
  score: number;
  score_breakdown: ScoreBreakdown;
  matched_count: number;
  missing_count: number;
  extra_count: number;
};

export type InterviewQuestion = {
  skill: string;
  question: string;
  difficulty: "basic" | "intermediate" | "advanced";
  why: string;
};

export type InterviewResponse = {
  questions: InterviewQuestion[];
  missing_skills: string[];
  focus_skills: string[];
  model: string;
  latency_ms: number;
};

export type HealthResponse = {
  status: string;
  model_loaded: boolean;
  backend: string;
  model_dir: string;
  version: string;
  gemini_configured: boolean;
  /** Absent on older APIs; a true flag is not proof of a successful OCR call. */
  ocr_enabled?: boolean;
};
