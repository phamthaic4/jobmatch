"use client";

import { useState } from "react";
import { Plus, X } from "lucide-react";

const TONE = {
  neutral: "border-slate-200 bg-slate-50 text-slate-700",
  matched: "border-emerald-200 bg-emerald-50 text-emerald-700",
  missing: "border-amber-200 bg-amber-50 text-amber-800",
  extra: "border-slate-200 bg-white text-slate-500",
} as const;

type Tone = keyof typeof TONE;

export function SkillChips({
  items,
  tone = "neutral",
  onRemove,
  onAdd,
  emptyText = "(không có)",
  label = "danh sách kỹ năng",
  disabled = false,
}: {
  items: string[];
  tone?: Tone;
  onRemove?: (skill: string) => void;
  onAdd?: (skill: string) => void;
  emptyText?: string;
  label?: string;
  disabled?: boolean;
}) {
  const [draft, setDraft] = useState("");

  function submit() {
    const value = draft.trim();
    if (disabled || !value || !onAdd) return;
    onAdd(value);
    setDraft("");
  }

  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label={label}>
      {items.length === 0 ? (
        <p className="text-xs text-slate-500">{emptyText}</p>
      ) : null}

      {items.map((skill) => (
        <span
          key={skill}
          className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs ${TONE[tone]}`}
        >
          {skill}
          {onRemove ? (
            <button
              type="button"
              onClick={() => {
                if (!disabled) onRemove(skill);
              }}
              disabled={disabled}
              aria-label={`Xoá ${skill} khỏi ${label}`}
              className="-mr-1 grid h-6 w-6 shrink-0 place-items-center rounded-full text-slate-400 hover:bg-slate-200/70 hover:text-rose-600 disabled:opacity-50"
            >
              <X size={12} aria-hidden />
            </button>
          ) : null}
        </span>
      ))}

      {onAdd ? (
        <span className="inline-flex items-center gap-1">
          <input
            value={draft}
            disabled={disabled}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                submit();
              }
            }}
            placeholder="thêm skill…"
            aria-label={`Thêm kỹ năng cho ${label}`}
            className="h-7 w-32 rounded-full border border-dashed border-slate-300 bg-white px-3 text-xs outline-none focus:border-indigo-400 disabled:opacity-50"
          />
          <button
            type="button"
            onClick={submit}
            disabled={disabled || !draft.trim()}
            aria-label={`Thêm kỹ năng vào ${label}`}
            className="inline-flex h-7 items-center gap-1 rounded-full border border-slate-200 bg-white px-2.5 text-xs text-slate-600 hover:bg-slate-50 disabled:opacity-50"
          >
            <Plus size={12} aria-hidden />
            Thêm
          </button>
        </span>
      ) : null}
    </div>
  );
}
