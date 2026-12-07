import { useState } from "react";

import { ApiError } from "@/shared/api/http";
import { Button, Dialog } from "@/shared/ui";
import { type BriefSlot } from "./planApi";
import { useKeepTsia, useRunTsia, useTsia } from "./researchToolsApi";

const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "It could not be started. Try again.");

/** TSIA research: the Studio agent "TSIA Scraper" reads public tsia.com pages about the slot's topic and comes back with findings (a page, a summary and, when the page states one, a statistic). Run when the author clicks (asks first: a paid Studio run, a few a day for the team); the answer arrives a little later. Untick what is off-topic: only the ticked findings go to the writer, each with its TSIA link. The agent cannot open TSIA's paid portal. Nothing is drafted or sent. */
export function TsiaBlock({ item, topic }: { item: BriefSlot; topic: string | null }) {
  const tsia = useTsia(item.run_id);
  const run = useRunTsia(item.run_id);
  const keep = useKeepTsia(item.run_id);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (item.project || item.slot_state === "triggered") return null;
  const view = tsia.data;
  const typed = (topic ?? "").trim();
  const running = view?.state === "running";
  const go = () => run.mutate(typed || null, { onSuccess: () => { setAsking(false); setError(null); }, onError: (e) => { setAsking(false); setError(why(e)); } });
  const tick = (url: string, on: boolean) => keep.mutate((view?.items ?? []).filter((i) => (i.url === url ? on : i.kept)).map((i) => i.url), { onError: (e) => setError(why(e)) });
  return (
    <section aria-label="TSIA research" className="flex flex-col gap-2 rounded-md border border-line-subtle bg-surface-overlay p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">TSIA research</h3>
        <Button size="sm" variant="secondary" className="ml-auto" disabled={!typed || running || view?.can_run === false} loading={run.isPending} onClick={() => setAsking(true)}>
          {running ? "Running…" : "Run TSIA research"}
        </Button>
      </div>
      <p className="text-xs text-fg-muted">
        {typed ? `Reads public tsia.com pages about “${typed}”.` : "Type a topic above first: TSIA is searched for it."} It can't open TSIA's paid portal. A paid Studio run; the findings appear here a little later.
        {view?.can_run === false ? " Not switched on yet: an admin turns it on in Settings → Agents & Workflows." : ""}
      </p>
      {running ? <p role="status" className="text-sm text-fg-muted">TSIA research is running. The findings appear here when it is done.</p> : null}
      {view?.state === "failed" && view.note ? <p role="alert" className="text-xs text-danger">{view.note}</p> : null}
      {view?.state === "done" && view.note ? <p className="text-xs text-fg-muted">{view.note}</p> : null}
      {view?.items.length ? (
        <ul className="flex flex-col gap-2" aria-label="TSIA findings">
          {view.items.map((i) => (
            <li key={i.url} className="flex flex-col gap-0.5 text-sm">
              <label className="flex flex-wrap items-baseline gap-x-2">
                <input type="checkbox" checked={i.kept} disabled={keep.isPending} aria-label={`Use: ${i.title}`} onChange={(e) => tick(i.url, e.target.checked)} />
                <a className="text-accent hover:underline" href={i.url} target="_blank" rel="noreferrer">{i.title}</a>
              </label>
              {i.summary ? <span className="ml-6 text-xs text-fg-muted">{i.summary}</span> : null}
              {i.stat ? <span className="ml-6 text-xs">Statistic as TSIA states it: {i.stat}</span> : null}
            </li>
          ))}
        </ul>
      ) : null}
      {view?.ideas.length ? (
        <div className="flex flex-col gap-1">
          <p className="text-xs font-medium">Content ideas it suggested</p>
          <ul className="list-disc pl-5 text-sm" aria-label="TSIA content ideas">
            {view.ideas.map((idea) => <li key={idea}>{idea}</li>)}
          </ul>
        </div>
      ) : null}
      {view ? <p className="text-xs text-fg-muted">{view.runs_left_today} of {view.daily_limit} TSIA runs left today.</p> : null}
      {error ? <p role="alert" className="text-xs text-danger">{error}</p> : null}
      <Dialog open={asking} onOpenChange={setAsking} title="Run TSIA research?" description="This starts one paid Studio run of the TSIA agent for this slot. Nothing is drafted or sent."
        footer={<><Button variant="secondary" size="sm" onClick={() => setAsking(false)}>Cancel</Button><Button variant="primary" size="sm" loading={run.isPending} onClick={go}>Start TSIA run</Button></>}>
        <p className="text-sm text-fg-muted">The agent reads public tsia.com pages only and comes back with findings and their links. It uses the daily agent budget, and the team can run it a few times a day. Only the findings you keep go to the writer.</p>
      </Dialog>
    </section>
  );
}
