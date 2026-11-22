import { Card } from "@/shared/ui";
import { day } from "./fmt";
import type { TrendPoint } from "./organicApi";

const LINES = [["chatgpt", "ChatGPT", "text-tag-blue-fg"], ["claude", "Claude", "text-tag-amber-fg"], ["google_aio", "Google AI Overviews", "text-tag-green-fg"]] as const;
const W = 640, H = 180, PAD = 28;

/** Citations by week, one line per engine, drawn from the weekly reads only (a week an engine was not read is a gap in its line, never a zero). */
export function TrendChart({ trend }: { trend: TrendPoint[] }) {
  const max = Math.max(1, ...trend.flatMap((p) => LINES.map(([k]) => p[k] ?? 0)));
  const x = (i: number) => PAD + (trend.length < 2 ? (W - 2 * PAD) / 2 : (i * (W - 2 * PAD)) / (trend.length - 1));
  const y = (v: number) => H - PAD - (v / max) * (H - 2 * PAD);
  return (
    <Card aria-label="Trend" className="flex flex-col gap-3 p-4">
      <h2 className="text-base font-semibold">Citations by week</h2>
      {trend.length === 0 ? <p className="text-sm text-fg-muted">No weekly reads yet, so there is nothing to draw.</p> : (
        <>
          <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Weekly citations per engine" className="h-auto w-full max-w-3xl">
            <line x1={PAD} y1={H - PAD} x2={W - PAD} y2={H - PAD} stroke="currentColor" opacity={0.25} />
            {LINES.map(([key, , tone]) => {
              const pts = trend.map((p, i) => (p[key] === null ? null : ([x(i), y(p[key] as number)] as const)));
              return <g key={key} className={tone}>{pts.map((p, i) => (p && pts[i + 1] ? <line key={i} x1={p[0]} y1={p[1]} x2={pts[i + 1]![0]} y2={pts[i + 1]![1]} stroke="currentColor" strokeWidth={2} /> : null))}{pts.map((p, i) => (p ? <circle key={i} cx={p[0]} cy={p[1]} r={3} fill="currentColor" /> : null))}</g>;
            })}
            {trend.map((p, i) => <text key={p.week} x={x(i)} y={H - 8} textAnchor="middle" fontSize={10} fill="currentColor" opacity={0.7}>{day(p.week)}</text>)}
          </svg>
          <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-fg-muted">{LINES.map(([, name, tone]) => <li key={name} className={tone}><span aria-hidden className="mr-1 inline-block size-2 rounded-full bg-current align-middle" /><span className="text-fg-muted">{name}</span></li>)}</ul>
        </>
      )}
    </Card>
  );
}
