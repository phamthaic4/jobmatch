export type ProgressStep = {
  id: string;
  label: string;
  status: "waiting" | "working" | "done" | "error" | "skipped";
};

const STATUS: Record<ProgressStep["status"], string> = {
  waiting: "Chưa bắt đầu",
  working: "Đang chờ phản hồi",
  done: "Hoàn tất",
  error: "Lỗi",
  skipped: "Bỏ qua",
};

export function ProgressLog({ steps }: { steps: ProgressStep[] }) {
  return (
    <div role="status" aria-live="polite" aria-atomic="true" className="space-y-1 text-xs text-slate-600">
      {steps.map((step) => (
        <p key={step.id} className={step.status === "error" ? "text-rose-700" : undefined}>
          {step.label} — {STATUS[step.status]}
        </p>
      ))}
    </div>
  );
}
