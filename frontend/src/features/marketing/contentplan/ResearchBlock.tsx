import { useState } from "react";

import { ApiError } from "@/shared/api/http";
import { Button, Dialog, Tag, toast } from "@/shared/ui";
import { type BriefSlot, useRunResearch } from "./planApi";

const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "It could not be started. Try again.");

/** The Research agent's part of a slot's brief: its status, the suggested themes (one click fills the topic), its sources, why a run did not finish, and "Run research now" (asks first: a paid Studio run). */
export function ResearchBlock({ item, onTopic }: { item: BriefSlot; onTopic: (topic: string) => void }) {
  const run = useRunResearch();
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (item.project || item.slot_state === "triggered") return null;
  const status = item.research_status ?? "none";
  const themes = item.research_themes ?? [];
  const sources = item.research_sources ?? [];
  const go = () => run.mutate(item.run_id, { onSuccess: () => { setAsking(false); setError(null); toast.success("Research started. The keyword set and themes appear here when it lands."); }, onError: (e) => { setAsking(false); setError(why(e)); } });
  return (
    <section aria-label="Research" className="flex flex-col gap-2 rounded-md border border-line-subtle bg-surface-overlay p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">Research</h3>
        {status === "running" ? <Tag color="amber">Running</Tag> : status === "done" ? <Tag color="green">Done</Tag> : status === "failed" ? <Tag color="red">Did not finish</Tag> : <Tag color="gray">Not run</Tag>}
        <Button size="sm" variant="secondary" className="ml-auto" disabled={run.isPending || status === "running"} title="Asks the Research agent for a keyword set and up to 5 suggested themes for this slot. Paid: it asks first." onClick={() => { setError(null); setAsking(true); }}>Run research now</Button>
      </div>
      {themes.length ? (
        <div className="flex flex-col gap-1" aria-label="Suggested themes">
          <p className="text-xs text-fg-muted">Suggested themes. Pick one to use it as the topic.</p>
          <div className="flex flex-wrap gap-1.5">
            {themes.map((t) => <button key={t} type="button" className="max-w-full rounded-full border border-line px-2.5 py-1 text-left text-xs text-fg hover:bg-surface-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" onClick={() => onTopic(t)}>{t}</button>)}
          </div>
        </div>
      ) : null}
      {sources.length ? (
        <ul className="flex flex-col gap-0.5 text-xs text-fg-muted" aria-label="Research sources">
          {sources.map((s) => <li key={s.url} className="break-words"><a className="text-accent hover:underline" href={s.url} target="_blank" rel="noreferrer">{s.title || s.url}</a>{s.why ? ` · ${s.why}` : ""}</li>)}
        </ul>
      ) : null}
      {status === "failed" && item.research_note ? <p role="alert" className="text-xs text-danger">{item.research_note}</p> : null}
      {error ? <p role="alert" className="text-xs text-danger">{error}</p> : null}
      <Dialog open={asking} onOpenChange={setAsking} title="Run research now?" description="This starts one paid Studio run of the Research agent for this slot. Nothing is drafted or sent."
        footer={<><Button variant="secondary" size="sm" onClick={() => setAsking(false)}>Cancel</Button><Button variant="primary" size="sm" loading={run.isPending} onClick={go}>Run research</Button></>}>
        <p className="text-sm text-fg-muted">It uses the daily agent budget. You get a keyword set (impressions and clicks only) for the researcher to approve on Content &gt; Research, and up to 5 suggested themes here to use as the topic. Nothing is drafted, sent or posted.</p>
      </Dialog>
    </section>
  );
}
