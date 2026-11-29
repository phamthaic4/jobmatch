import type { ReactNode } from "react";

export function Card({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string;
  subtitle?: string;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white shadow-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-100 px-4 py-3">
        <h2 className="text-sm font-medium text-slate-900">{title}</h2>
        {subtitle ? <p className="text-xs text-slate-500">{subtitle}</p> : null}
      </div>
      <div className="px-4 py-4">{children}</div>
      {footer ? (
        <div className="border-t border-slate-100 px-4 py-2 text-xs text-slate-500">
          {footer}
        </div>
      ) : null}
    </section>
  );
}

export function Skeleton({ lines = 3 }: { lines?: number }) {
  return (
    <div className="flex flex-col gap-2" role="status" aria-live="polite">
      {Array.from({ length: lines }, (_, i) => (
        <div
          key={i}
          className="h-3 animate-pulse rounded bg-slate-100"
          style={{ width: `${100 - i * 12}%` }}
        />
      ))}
      <span className="sr-only">Đang tải</span>
    </div>
  );
}
