import type { MatchResponse } from "@/lib/types";
import { Card } from "./Card";
import { SkillChips } from "./SkillChips";

function Group({
  label,
  items,
  tone,
  emptyText,
}: {
  label: string;
  items: string[];
  tone: "matched" | "missing" | "extra";
  emptyText: string;
}) {
  return (
    <div>
      <div className="mb-2 flex items-baseline justify-between">
        <p className="text-xs font-medium text-slate-700">{label}</p>
        <p className="text-xs tabular-nums text-slate-400">{items.length}</p>
      </div>
      <SkillChips items={items} tone={tone} emptyText={emptyText} />
    </div>
  );
}

export function GapPanel({ match }: { match: MatchResponse | null }) {
  return (
    <Card
      title="Gap kỹ năng"
      subtitle="POST /match"
      footer={
        match?.missing.length
          ? "Danh sách “Còn thiếu” chính là đầu vào của /interview-prep."
          : "Không còn kỹ năng thiếu — /interview-prep sẽ hỏi sâu vào kỹ năng JD."
      }
    >
      {!match ? (
        <p className="text-xs text-slate-500">Chưa có kết quả.</p>
      ) : (
        <div className="space-y-4">
          <Group
            label="Đáp ứng yêu cầu"
            items={match.matched}
            tone="matched"
            emptyText="CV chưa khớp kỹ năng nào của JD"
          />
          <Group
            label="Còn thiếu"
            items={match.missing}
            tone="missing"
            emptyText="Không thiếu kỹ năng nào"
          />
          <Group
            label="CV có, JD không cần"
            items={match.extra}
            tone="extra"
            emptyText="Không có"
          />
        </div>
      )}
    </Card>
  );
}
