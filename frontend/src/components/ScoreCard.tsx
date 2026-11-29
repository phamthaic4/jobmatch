import type { MatchResponse } from "@/lib/types";
import { Card } from "./Card";

function verdict(match: MatchResponse) {
  const total = match.matched_count + match.missing_count;
  if (total === 0) return "JD không có kỹ năng nào";
  if (match.matched_count === 0) return "chưa khớp kỹ năng nào";
  if (match.missing_count === 0) return "phủ toàn bộ kỹ năng JD";
  if (match.missing_count <= 2) return `còn thiếu ${match.missing_count} kỹ năng JD`;
  return `đáp ứng ${match.matched_count}/${total} kỹ năng của JD`;
}

function Bar({ value, tone = "bg-indigo-500" }: { value: number; tone?: string }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
      <div
        className={`h-full rounded-full ${tone}`}
        style={{ width: `${Math.round(value * 100)}%` }}
      />
    </div>
  );
}

export function ScoreCard({ match }: { match: MatchResponse | null }) {
  if (!match) {
    return (
      <Card title="Độ khớp kỹ năng" subtitle="POST /match">
        <p className="text-xs text-slate-500">
          Chưa có kết quả. Bấm <b>Phân tích gap</b> để gọi model.
        </p>
      </Card>
    );
  }

  const b = match.score_breakdown;
  const jdTotal = match.matched.length + match.missing.length;
  const perSkill = jdTotal ? b.overlap_weight / jdTotal : 0;

  return (
    <Card
      title="Độ khớp kỹ năng"
      subtitle={b.formula}
      footer={
        <>
          Điểm từng kỹ năng bên dưới là <b>phần overlap</b> ({b.overlap_weight} chia đều cho{" "}
          {jdTotal} kỹ năng JD). Phần cosine ({b.tfidf_weight}) là đại diện toàn cục của
          TF-IDF nên không tách theo từng kỹ năng — số này đến thẳng từ{" "}
          <code>score_breakdown</code> của <code>/match</code>.
        </>
      }
    >
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-3xl font-semibold tabular-nums text-slate-900">
            {Math.round(match.score * 100)}
            <span className="text-base font-medium text-slate-400">%</span>
          </p>
          <p className="text-xs text-slate-500">score {match.score.toFixed(4)}</p>
        </div>
        <p className="text-sm font-medium text-slate-700">{verdict(match)}</p>
      </div>

      <div className="mt-4 space-y-3">
        <div>
          <div className="flex justify-between text-xs text-slate-500">
            <span>Overlap JD</span>
            <span className="tabular-nums text-slate-700">
              {match.matched_count} / {jdTotal} · {b.overlap_ratio.toFixed(3)}
            </span>
          </div>
          <div className="mt-1">
            <Bar value={b.overlap_ratio} tone="bg-emerald-500" />
          </div>
        </div>
        <div>
          <div className="flex justify-between text-xs text-slate-500">
            <span>TF-IDF cosine</span>
            <span className="tabular-nums text-slate-700">{b.tfidf_cosine.toFixed(3)}</span>
          </div>
          <div className="mt-1">
            <Bar value={b.tfidf_cosine} />
          </div>
        </div>
      </div>

      {match.matched.length ? (
        <ul className="mt-4 space-y-1.5">
          {match.matched.map((skill) => (
            <li key={skill} className="flex items-center gap-3">
              <span className="w-36 shrink-0 truncate text-xs text-slate-600" title={skill}>
                {skill}
              </span>
              <span className="min-w-0 flex-1">
                <Bar value={perSkill} tone="bg-emerald-400" />
              </span>
              <span className="w-16 shrink-0 text-right text-xs tabular-nums text-slate-500">
                +{perSkill.toFixed(3)}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}
