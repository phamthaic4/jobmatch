import { Fragment } from "react";
import { validSpans, type SkillSpan } from "@/lib/types";

export function SkillHighlight({ text, spans, label }: {
  text: string;
  spans: SkillSpan[];
  label: string;
}) {
  const points = Array.from(text);
  const mentions = validSpans(text, spans);
  let cursor = 0;
  const nodes = mentions.map((span) => {
    const prefix = points.slice(cursor, span.start).join("");
    cursor = span.end;
    return (
      <Fragment key={`${span.start}-${span.end}`}>
        {prefix}<mark className="rounded bg-amber-100 text-slate-900" title={span.skill}>
          {points.slice(span.start, span.end).join("")}
        </mark>
      </Fragment>
    );
  });
  return (
    <div className="mt-3 space-y-2">
      <p className="text-xs text-slate-500">
        {label}: phần tô sáng là các lượt nhắc đến kỹ năng do model phát hiện, không phải bằng chứng thành thạo. Kỹ năng tự thêm không được tô sáng.
      </p>
      <div aria-label={label} className="max-h-64 overflow-y-auto whitespace-pre-wrap break-words rounded-lg border border-slate-200 p-3 text-sm leading-6 text-slate-700">
        {nodes}{points.slice(cursor).join("")}
      </div>
    </div>
  );
}
