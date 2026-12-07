import { useState } from "react";

import { ApiError } from "@/shared/api/http";
import { Button, Tag } from "@/shared/ui";
import { type BriefSlot } from "./planApi";
import { type WhoShowsUpResult, type WhoShowsUpRow, useWhoShowsUp } from "./researchToolsApi";

const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "It could not be searched. Try again.");
const KIND: Record<WhoShowsUpRow["kind"], string> = { beacon: "Beacon", competitor: "Competitor", other: "Other" };

/** Who shows up for this topic: the sites and companies that come up on Google and the web for the slot's topic, each marked Beacon, a tracked competitor or other, with the AI answers gaps that read like the topic. Found when the author clicks (never by itself, two searches a click on the team's daily limit). Read-only: nothing is saved or sent. */
export function WhoShowsUpBlock({ item, topic }: { item: BriefSlot; topic: string | null }) {
  const find = useWhoShowsUp();
  const [result, setResult] = useState<WhoShowsUpResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (item.project || item.slot_state === "triggered") return null;
  const typed = (topic ?? "").trim();
  const go = () => find.mutate(typed, { onSuccess: (r) => { setError(null); setResult(r); }, onError: (e) => setError(why(e)) });
  return (
    <section aria-label="Who shows up for this topic" className="flex flex-col gap-2 rounded-md border border-line-subtle bg-surface-overlay p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">Who shows up for this topic</h3>
        <Button size="sm" variant="secondary" className="ml-auto" disabled={!typed} loading={find.isPending} onClick={go}>
          Check who shows up
        </Button>
      </div>
      <p className="text-xs text-fg-muted">{typed ? `Searches Google and the web for “${typed}” and marks Beacon and the competitors you track.` : "Type a topic above first: the web is searched for it."} Two searches a click; the team has a daily limit. Nothing is saved.</p>
      {result ? (
        <p className="text-sm">{result.beacon_found ? "Beacon shows up for this topic." : "Beacon does not show up for this topic."}</p>
      ) : null}
      {result?.items.length ? (
        <ul className="flex flex-col gap-1.5" aria-label="Sites found">
          {result.items.map((i) => (
            <li key={i.url} className="flex flex-wrap items-baseline gap-x-2 text-sm">
              <Tag color={i.kind === "beacon" ? "green" : i.kind === "competitor" ? "red" : "gray"}>{i.kind === "competitor" && i.competitor ? i.competitor : KIND[i.kind]}</Tag>
              <a className="text-accent hover:underline" href={i.url} target="_blank" rel="noreferrer">{i.title}</a>
              <span className="text-xs text-fg-muted">{i.site}</span>
            </li>
          ))}
        </ul>
      ) : null}
      {result?.ai_gaps.length ? (
        <div className="flex flex-col gap-1">
          <p className="text-xs font-medium">AI answers that name others instead of Beacon</p>
          <ul className="flex flex-col gap-1" aria-label="AI answer gaps">
            {result.ai_gaps.map((g) => (
              <li key={`${g.engine}|${g.prompt}`} className="text-sm">
                {g.prompt} <span className="text-xs text-fg-muted">{g.engine}{g.cited_instead.length ? ` · cited instead: ${g.cited_instead.join(", ")}` : ""}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {result ? <p className="text-xs text-fg-muted">{result.note ? `${result.note} ` : ""}{result.calls_left_today} searches left today.</p> : null}
      {error ? <p role="alert" className="text-xs text-danger">{error}</p> : null}
    </section>
  );
}
