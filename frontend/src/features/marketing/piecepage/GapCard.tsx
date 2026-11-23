import { Link } from "react-router-dom";

import { Card } from "@/shared/ui";
import { day } from "../organic/fmt";
import type { PieceGap } from "./gap";

/** "The gap this piece closes": the question, who is cited instead, how long we have been missing. Read only; the gap is acted on from the AI answers page. */
export function GapCard({ gap }: { gap: PieceGap }) {
  const rows: [string, string][] = [
    ["Question", gap.question], ["Engine", gap.engine ?? ""], ["Cited instead", (gap.cited_instead ?? []).join(", ")],
    ["Seen", [gap.first_seen ? `since ${day(gap.first_seen)}` : "", gap.seen_weeks ? `${gap.seen_weeks} week${gap.seen_weeks === 1 ? "" : "s"}` : ""].filter(Boolean).join(", ")],
  ];
  return (
    <Card aria-label="The gap this piece closes" className="flex flex-col gap-2 p-3">
      <h2 className="text-sm font-semibold">The gap this piece closes</h2>
      <dl className="grid grid-cols-[6.5rem_minmax(0,1fr)] gap-x-3 gap-y-1 text-sm">
        {rows.filter(([, v]) => v).map(([k, v]) => <div key={k} className="contents"><dt className="text-fg-muted">{k}</dt><dd className="break-words">{v}</dd></div>)}
      </dl>
      <Link className="text-sm text-brand underline" to={gap.url}>Open it on the AI answers page</Link>
    </Card>
  );
}
