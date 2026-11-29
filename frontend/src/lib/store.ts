import { MAX_TEXT_CODEPOINTS, validSpans, type MatchResponse, type SkillSpan } from "./types";

export type Session = {
  cvText: string;
  jdText: string;
  /** Spans are bound to the exact source texts above, including whitespace. */
  cvSpans: SkillSpan[];
  jdSpans: SkillSpan[];
  cvWarnings: string[];
  cvSkills: string[];
  jdSkills: string[];
  /** Gap do /match trả về — không tự so lại ở trình duyệt để tránh lệch với backend. */
  missingSkills: string[];
  match: MatchResponse;
};

const KEY = "jobmatch.session.v1";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isSkills(value: unknown): value is string[] {
  return (
    Array.isArray(value) &&
    value.every((skill) => typeof skill === "string" && skill.trim().length > 0) &&
    new Set(value).size === value.length
  );
}

function isRatio(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 1;
}

function isMatch(value: unknown): value is MatchResponse {
  if (!isRecord(value) || !isRecord(value.score_breakdown)) return false;
  const b = value.score_breakdown;
  return (
    isSkills(value.matched) &&
    isSkills(value.missing) &&
    isSkills(value.extra) &&
    value.matched_count === value.matched.length &&
    value.missing_count === value.missing.length &&
    value.extra_count === value.extra.length &&
    value.matched.length + value.missing.length > 0 &&
    isRatio(value.score) &&
    isRatio(b.tfidf_cosine) &&
    isRatio(b.overlap_ratio) &&
    isRatio(b.tfidf_weight) &&
    isRatio(b.overlap_weight) &&
    typeof b.formula === "string"
  );
}

function isSession(value: unknown): value is Session {
  if (!isRecord(value) || !isMatch(value.match)) return false;
  const missing = value.match.missing;
  return (
    typeof value.cvText === "string" &&
    typeof value.jdText === "string" &&
    value.jdText.trim().length > 0 &&
    Array.from(value.cvText).length <= MAX_TEXT_CODEPOINTS &&
    Array.from(value.jdText).length <= MAX_TEXT_CODEPOINTS &&
    Array.isArray(value.cvWarnings) &&
    value.cvWarnings.every((warning) => typeof warning === "string") &&
    Array.isArray(value.cvSpans) &&
    validSpans(value.cvText, value.cvSpans).length === value.cvSpans.length &&
    Array.isArray(value.jdSpans) &&
    validSpans(value.jdText, value.jdSpans).length === value.jdSpans.length &&
    isSkills(value.cvSkills) &&
    isSkills(value.jdSkills) &&
    value.jdSkills.length > 0 &&
    isSkills(value.missingSkills) &&
    value.missingSkills.length === missing.length &&
    value.missingSkills.every((skill, index) => skill === missing[index])
  );
}

export function clearSession() {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(KEY);
  } catch {
    return;
  }
}

export function loadSession(): Session | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(KEY);
    if (raw === null) return null;
    const parsed: unknown = JSON.parse(raw);
    if (isSession(parsed)) return parsed;
  } catch {
    clearSession();
    return null;
  }
  clearSession();
  return null;
}

export function saveSession(session: Session) {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(KEY, JSON.stringify(session));
  } catch {
    return;
  }
}
