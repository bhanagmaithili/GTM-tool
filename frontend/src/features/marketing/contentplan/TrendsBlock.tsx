import { useState } from "react";

import { ApiError } from "@/shared/api/http";
import { Button, Tag } from "@/shared/ui";
import { type BriefSlot } from "./planApi";
import { type TrendsResult, useFindTrends } from "./researchToolsApi";

const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "It could not be searched. Try again.");
const WORDS = { rising: "Interest is rising", falling: "Interest is falling", steady: "Interest is steady" } as const;
const COLOR = { rising: "green", falling: "red", steady: "gray" } as const;

/** Google Trends for this topic: whether interest has been rising or falling lately and which related searches are rising, found when the author clicks (never by itself, two searches a click on a small daily limit for the team). Picking a related search makes it the topic. Read-only: nothing is saved or sent. */
export function TrendsBlock({ item, topic, onTopic }: { item: BriefSlot; topic: string | null; onTopic: (topic: string) => void }) {
  const find = useFindTrends();
  const [result, setResult] = useState<TrendsResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (item.project || item.slot_state === "triggered") return null;
  const typed = (topic ?? "").trim();
  const go = () => find.mutate(typed, { onSuccess: (r) => { setError(null); setResult(r); }, onError: (e) => setError(why(e)) });
  const list = (rows: { query: string; value: string }[], label: string) =>
    rows.length ? (
      <div className="flex flex-col gap-1">
        <p className="text-xs font-medium">{label}</p>
        <ul className="flex flex-col gap-1" aria-label={label}>
          {rows.map((r) => (
            <li key={r.query} className="flex flex-wrap items-baseline gap-x-2 text-sm">
              <span>{r.query}</span>
              <span className="text-xs text-fg-muted">{r.value}</span>
              <button type="button" className="rounded-full border border-line px-2 py-0.5 text-xs hover:bg-surface-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" aria-label={`Use as topic: ${r.query}`} onClick={() => onTopic(r.query)}>Use as topic</button>
            </li>
          ))}
        </ul>
      </div>
    ) : null;
  return (
    <section aria-label="Google Trends" className="flex flex-col gap-2 rounded-md border border-line-subtle bg-surface-overlay p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">Google Trends</h3>
        <Button size="sm" variant="secondary" className="ml-auto" disabled={!typed} loading={find.isPending} onClick={go}>
          Check trends
        </Button>
      </div>
      <p className="text-xs text-fg-muted">{typed ? `Asks Google Trends about “${typed}” over the last 12 months.` : "Type a topic above first: Google Trends is searched for it."} Two searches a click; the team has a small daily limit. Nothing is saved.</p>
      {result?.direction ? (
        <p className="flex items-center gap-2 text-sm">
          <Tag color={COLOR[result.direction]}>{WORDS[result.direction]}</Tag>
          {result.change_pct !== null ? <span className="text-xs text-fg-muted">{result.change_pct > 0 ? "+" : ""}{result.change_pct}% in the last weeks against the weeks before</span> : null}
        </p>
      ) : null}
      {result ? list(result.rising, "Rising related searches") : null}
      {result ? list(result.top, "Top related searches") : null}
      {result ? <p className="text-xs text-fg-muted">{result.note ? `${result.note} ` : ""}{result.calls_left_today} of {result.daily_limit} searches left today.</p> : null}
      {error ? <p role="alert" className="text-xs text-danger">{error}</p> : null}
    </section>
  );
}
