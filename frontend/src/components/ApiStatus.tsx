"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { RefreshCw } from "lucide-react";
import { API_BASE, ApiError, getHealth } from "@/lib/api";
import type { HealthResponse } from "@/lib/types";

type State =
  | { kind: "checking" }
  | { kind: "up"; health: HealthResponse }
  | { kind: "down"; message: string };

export function ApiStatus() {
  const [state, setState] = useState<State>({ kind: "checking" });
  const version = useRef(0);

  const check = useCallback(async () => {
    const requestVersion = ++version.current;
    setState({ kind: "checking" });
    try {
      const health = await getHealth();
      if (version.current !== requestVersion) return;
      setState({ kind: "up", health });
    } catch (error) {
      if (version.current !== requestVersion) return;
      setState({
        kind: "down",
        message:
          error instanceof ApiError
            ? error.message
            : `Không đọc được /health ở ${API_BASE}`,
      });
    }
  }, []);

  useEffect(() => {
    void check();
    return () => {
      version.current += 1;
    };
  }, [check]);

  const dot =
    state.kind === "up"
      ? "bg-emerald-500"
      : state.kind === "checking"
        ? "bg-slate-300"
        : "bg-rose-500";

  const label =
    state.kind === "up"
      ? [
          state.health.backend,
          state.health.model_loaded ? "model ok" : "model chưa nạp",
          state.health.ocr_enabled === undefined ? "API cũ · chưa xác nhận OCR"
            : state.health.ocr_enabled ? "OCR bật (cấu hình)" : "OCR tắt",
          state.health.gemini_configured ? "Gemini đã cấu hình" : "thiếu GOOGLE_API_KEY",
        ].join(" · ")
      : state.kind === "checking"
        ? "đang kiểm tra API…"
        : state.message;

  return (
    <div className="flex min-w-0 max-w-full items-center gap-2">
      <span className="flex min-w-0 items-center gap-2 rounded-full border border-slate-200 bg-white px-3 py-1 text-xs text-slate-600">
        <span className={`h-2 w-2 shrink-0 rounded-full ${dot}`} aria-hidden />
        <span className="min-w-0 max-w-[22rem] truncate" title={label}>
          {label}
        </span>
      </span>
      <button
        type="button"
        onClick={() => void check()}
        disabled={state.kind === "checking"}
        className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-slate-200 bg-white text-slate-500 hover:bg-slate-50 disabled:opacity-50"
        aria-label="Kiểm tra lại API"
      >
        <RefreshCw size={14} aria-hidden />
      </button>
    </div>
  );
}
