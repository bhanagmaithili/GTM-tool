import { formatDateTime } from "@/shared/lib/format";

export interface CostLine {
  stage: string;
  agent: string;
  calls?: number | null;
  cost_usd?: number | null;
  at: string;
}

const money = (value: number) => `$${value.toFixed(value < 1 ? 4 : 2)}`;

/** What the real Studio calls behind this piece cost: one line per call with its model calls and the dollars Studio reported (no figure, no guess). Shown only when a real agent worked on the piece. */
export function RunCost({ lines }: { lines?: CostLine[] }) {
  if (!lines?.length) return null;
  const total = lines.reduce((sum, line) => sum + (line.cost_usd ?? 0), 0);
  const known = lines.some((line) => line.cost_usd != null);
  return (
    <section aria-label="Agent cost" className="flex flex-col gap-1 text-sm">
      <h3 className="font-medium">Agent cost{known ? `: ${money(total)}` : ""}</h3>
      <ul className="flex flex-col gap-0.5 text-fg-muted">
        {lines.map((line, i) => (
          <li key={`${line.stage}-${i}`}>
            {line.stage} ({line.agent}): {line.calls != null ? `${line.calls} call${line.calls === 1 ? "" : "s"}` : "calls not reported"}, {line.cost_usd != null ? money(line.cost_usd) : "no cost reported"} <span className="text-xs">{formatDateTime(line.at)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
