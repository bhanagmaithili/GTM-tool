import { useState } from "react";

import { ApiError } from "@/shared/api/http";
import { Button, Dialog, Tag } from "@/shared/ui";
import { type WebSourcesResult, useFindWebSources, useKeepWebSources, useRunResearch } from "./planApi";
import type { WebSource } from "./researchApi";

const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "It could not be searched. Try again.");

/** Suggest new topics: step one looks at what already ranks and who else writes about it (the top Google results for the topic and a page from up to two competitors, found when the author clicks, on the team's daily search limit). The author unticks the off-topic ones;
 * the Research agent only gets the kept pages. Step two (where "Run research now" is shown) asks the agent for topic suggestions from them: a paid run, asked first. Nothing is written, drafted or sent. */
export function NewTopicsBlock({ runId, topic, sources, themes, showRun = false, locked = false, onTopic }: { runId: string; topic: string | null; sources: WebSource[]; themes?: string[]; showRun?: boolean; locked?: boolean; onTopic?: (topic: string) => void }) {
  const find = useFindWebSources(runId);
  const keep = useKeepWebSources(runId);
  const run = useRunResearch();
  const [result, setResult] = useState<WebSourcesResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  if (locked) return null;
  const typed = (topic ?? "").trim();
  const go = () => find.mutate(typed || null, { onSuccess: (r) => { setError(null); setResult(r); }, onError: (e) => setError(why(e)) });
  const tick = (url: string, on: boolean) => keep.mutate(sources.filter((s) => (s.url === url ? on : s.kept)).map((s) => s.url), { onError: (e) => setError(why(e)) });
  const suggest = () => run.mutate(runId, { onSuccess: () => { setAsking(false); setError(null); }, onError: (e) => { setAsking(false); setError(why(e)); } });
  const kept = sources.filter((s) => s.kept).length;
  return (
    <section aria-label="Suggest new topics" className="flex flex-col gap-2 rounded-md border border-line-subtle bg-surface-overlay p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">Suggest new topics</h3>
        <Button size="sm" variant="secondary" className="ml-auto" loading={find.isPending} onClick={go}>
          Search the web
        </Button>
      </div>
      <p className="text-xs text-fg-muted">
        Step 1: {typed ? `finds the top Google results for “${typed}”` : "finds the top Google results for the slot's channel"} and a page from up to two competitors. Untick what is off-topic. Up to 3 searches a click; the team has {result?.daily_cap ?? 50} a day. Step 2: {showRun ? "suggest topics from the kept pages." : "press Run research now below: the agent suggests topics from the kept pages."}
      </p>
      {sources.length ? (
        <ul className="flex flex-col gap-1.5" aria-label="Pages found">
          {sources.map((s) => (
            <li key={s.url} className="flex flex-col gap-0.5 text-sm">
              <label className="flex flex-wrap items-baseline gap-x-2">
                <input type="checkbox" checked={s.kept} disabled={keep.isPending} aria-label={`Use: ${s.title}`} onChange={(e) => tick(s.url, e.target.checked)} />
                <a className="text-accent hover:underline" href={s.url} target="_blank" rel="noreferrer">{s.title}</a>
                <Tag color={s.kind === "competitor" ? "amber" : "gray"}>{s.kind === "competitor" ? "Competitor" : "Google result"}</Tag>
              </label>
              {s.summary ? <span className="ml-6 text-xs text-fg-muted">{s.summary}</span> : null}
            </li>
          ))}
        </ul>
      ) : null}
      {result ? <p className="text-xs text-fg-muted">{result.note ? `${result.note} ` : ""}{result.calls_left_today} searches left today.</p> : null}
      {showRun ? (
        <div className="flex flex-col gap-1">
          <Button size="sm" variant="secondary" className="self-start" disabled={!kept || run.isPending} onClick={() => setAsking(true)}>
            {themes?.length ? "Generate more topics" : "Suggest topics from these pages"}
          </Button>
          {themes?.length ? (
            <ul className="list-disc pl-5 text-sm" aria-label="Suggested topics">
              {themes.map((t) => <li key={t}>{t}{onTopic ? <button type="button" className="ml-2 rounded-full border border-line px-2 py-0.5 text-xs hover:bg-surface-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" aria-label={`Use this topic: ${t}`} onClick={() => onTopic(t)}>Use this topic</button> : null}</li>)}
            </ul>
          ) : null}
        </div>
      ) : null}
      {error ? <p role="alert" className="text-xs text-danger">{error}</p> : null}
      <Dialog open={asking} onOpenChange={setAsking} title="Suggest topics?" description="This starts one paid Studio run of the Research agent for this slot, using the pages you kept. Nothing is drafted or sent."
        footer={<><Button variant="secondary" size="sm" onClick={() => setAsking(false)}>Cancel</Button><Button variant="primary" size="sm" loading={run.isPending} onClick={suggest}>Suggest topics</Button></>}>
        <p className="text-sm text-fg-muted">It uses the daily agent budget. The suggested topics appear here when it finishes.</p>
      </Dialog>
    </section>
  );
}
