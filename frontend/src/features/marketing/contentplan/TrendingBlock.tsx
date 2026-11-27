import { useState } from "react";

import { ApiError } from "@/shared/api/http";
import { Button } from "@/shared/ui";
import { type TrendingResult, useFindTrending } from "./planApi";
import { isLinkedIn } from "./planFilters";

const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "It could not be searched. Try again.");

/** For a LinkedIn slot: current news and public discussion to pick a topic from, found when the author clicks (never by itself, at most a few searches a click and a daily limit for the team). It lists what was found; picking one only fills the topic. */
export function TrendingBlock({ channel, topic, onTopic }: { channel: string | null | undefined; topic: string | null; onTopic: (topic: string) => void }) {
  const find = useFindTrending();
  const [result, setResult] = useState<TrendingResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (!isLinkedIn(channel)) return null;
  const typed = (topic ?? "").trim();
  const go = () => find.mutate(typed || null, { onSuccess: (r) => { setError(null); setResult(r); }, onError: (e) => setError(why(e)) });
  return (
    <section aria-label="Trending topics" className="flex flex-col gap-2 rounded-md border border-line-subtle bg-surface-overlay p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">Trending topics</h3>
        <Button size="sm" variant="secondary" className="ml-auto" loading={find.isPending} onClick={go}>
          Find trending topics
        </Button>
      </div>
      <p className="text-xs text-fg-muted">{typed ? `Searches recent news about “${typed}”.` : "Searches recent news on SaaS, AI for enterprise software, and customer onboarding. Type a topic above to search that instead."} Up to 3 searches a click; the team has {result?.daily_cap ?? 50} a day.</p>
      {result?.items.length ? (
        <ul className="flex flex-col gap-2" aria-label="Trending results">
          {result.items.map((item) => (
            <li key={item.url} className="flex flex-col gap-0.5 text-sm">
              <div className="flex flex-wrap items-baseline gap-x-2">
                <a className="text-accent hover:underline" href={item.url} target="_blank" rel="noreferrer">{item.title}</a>
                <span className="text-xs text-fg-muted">{item.source}{item.published ? ` · ${item.published}` : ""}</span>
                <button type="button" className="rounded-full border border-line px-2 py-0.5 text-xs hover:bg-surface-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" onClick={() => onTopic(item.title)}>Use as topic</button>
              </div>
              {item.snippet ? <span className="text-xs text-fg-muted">{item.snippet}</span> : null}
            </li>
          ))}
        </ul>
      ) : null}
      {result ? <p className="text-xs text-fg-muted">{result.note ? `${result.note} ` : ""}{result.calls_left_today} searches left today.</p> : null}
      {error ? <p role="alert" className="text-xs text-danger">{error}</p> : null}
    </section>
  );
}
