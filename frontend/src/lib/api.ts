import { MAX_TEXT_CODEPOINTS, validSpans } from "./types";
import type {
  ExtractResponse,
  HealthResponse,
  InterviewResponse,
  MatchResponse,
} from "./types";

export const API_BASE = (
  process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000"
).replace(/\/$/, "");

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }

  /** 0 = không kết nối được, chưa có HTTP response nào. */
  get unreachable() {
    return this.status === 0;
  }
}

async function errorDetail(res: Response): Promise<string> {
  const fallback = res.statusText || `HTTP ${res.status}`;
  try {
    const body: unknown = await res.json();
    if (typeof body !== "object" || body === null || !("detail" in body)) return fallback;
    const detail = body.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((item: unknown) =>
          typeof item === "object" && item !== null && "msg" in item && typeof item.msg === "string"
            ? item.msg
            : JSON.stringify(item),
        )
        .join("; ");
    }
    return detail == null ? fallback : JSON.stringify(detail);
  } catch {
    return fallback;
  }
}

async function request<T>(path: string, payload?: unknown, timeoutMs = 60_000): Promise<T> {
  const controller = new AbortController();
  let status = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_, reject) => {
    timer = setTimeout(() => {
      reject(new ApiError(status, `API quá thời gian chờ (${timeoutMs / 1000} giây). Vui lòng thử lại.`));
      controller.abort();
    }, timeoutMs);
  });
  try {
    return await Promise.race([
      (async () => {
        const res = await fetch(`${API_BASE}${path}`, {
          ...(payload === undefined
            ? { cache: "no-store" }
            : {
                method: "POST",
                ...(payload instanceof FormData
                  ? { body: payload }
                  : {
                      headers: { "Content-Type": "application/json" },
                      body: JSON.stringify(payload),
                    }),
              }),
          signal: controller.signal,
        });
        status = res.status;
        if (!res.ok) throw new ApiError(res.status, await errorDetail(res));
        return (await res.json()) as T;
      })(),
      timeout,
    ]);
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError(
      status,
      error instanceof SyntaxError
        ? "API trả về JSON không hợp lệ."
        : `Không gọi được API ở ${API_BASE}. Kiểm tra kết nối mạng và máy chủ.`,
    );
  } finally {
    clearTimeout(timer);
  }
}

export async function extractSkills(text: string, normalize = true) {
  if (Array.from(text).length > MAX_TEXT_CODEPOINTS) {
    throw new ApiError(413, "Văn bản vượt quá 8000 ký tự. Vui lòng rút gọn; nội dung không bị cắt tự động.");
  }
  const response = await request<ExtractResponse>("/extract-skills", { text, normalize });
  return {
    ...response,
    text,
    spans: response.text === text ? validSpans(text, response.spans) : [],
  };
}

export async function extractDocumentSkills(file: File): Promise<ExtractResponse & { text: string }> {
  const data = new FormData();
  data.append("file", file);
  data.append("normalize", "true");
  let response: ExtractResponse;
  try {
    response = await request<ExtractResponse>("/extract-skills", data);
  } catch (error) {
    if (error instanceof ApiError) {
      const messages: Record<number, string> = {
        415: "Chỉ hỗ trợ tệp PDF, JPG, JPEG hoặc PNG đúng định dạng.",
        413: "Tệp vượt giới hạn dung lượng, số trang, số ký tự hoặc độ phân giải. Hãy chọn tệp nhỏ hơn.",
        422: "Không đọc được tài liệu. Hãy kiểm tra hướng dẫn bên dưới, thử tệp khác hoặc dán văn bản.",
      };
      if (messages[error.status]) throw new ApiError(error.status, `${messages[error.status]} ${error.message}`);
    }
    throw error;
  }
  if (typeof response.text !== "string" || !response.text.trim()) {
    throw new ApiError(422, "Tài liệu không có nội dung đọc được. Ảnh/PDF scan cần máy chủ bật OCR, hoặc bạn có thể dán nội dung CV.");
  }
  if (Array.from(response.text).length > MAX_TEXT_CODEPOINTS) {
    throw new ApiError(413, "Văn bản tài liệu vượt quá 8000 ký tự. Hãy chọn tệp ngắn hơn; nội dung không bị cắt tự động.");
  }
  return {
    ...response,
    text: response.text,
    spans: validSpans(response.text, response.spans),
    page_count: typeof response.page_count === "number" && Number.isInteger(response.page_count) && response.page_count > 0
      ? response.page_count : null,
    warnings: Array.isArray(response.warnings)
      ? response.warnings.filter((warning): warning is string => typeof warning === "string") : [],
  };
}

export function matchSkills(cvSkills: string[], jdSkills: string[]) {
  return request<MatchResponse>("/match", {
    cv_skills: cvSkills,
    jd_skills: jdSkills,
  });
}

export function interviewPrep(
  cvSkills: string[],
  jdSkills: string[],
  numQuestions: number,
) {
  return request<InterviewResponse>(
    "/interview-prep",
    { cv_skills: cvSkills, jd_skills: jdSkills, num_questions: numQuestions },
    200_000,
  );
}

export function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>("/health", undefined, 5_000);
}
