import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getListFeedsQueryKey, useChangeFeed, useFeedScriptText, useListFeeds } from "@/shared/api/generated/lead-feeds/lead-feeds";
import type { Feed } from "@/shared/api/generated/model";
import { Badge, Button, Dialog, EmptyState, ErrorState, Skeleton, Switch, toast } from "@/shared/ui";
import { LeadFeedDialog } from "./LeadFeedDialog";
import { problem } from "./forms";

const when = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString() : "Nothing yet");

function ScriptDialog({ feed, onClose }: { feed: Feed; onClose: () => void }) {
  const script = useFeedScriptText(feed.id, { origin: window.location.origin });
  const text = script.data?.text ?? "";
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Script for ${feed.name}`} description="Paste this into the sheet's Apps Script. The key is not in it: add it as the script property KEY."
      footer={<><Button variant="secondary" disabled={!text} onClick={() => void navigator.clipboard.writeText(text).then(() => toast.success("Script copied"))}>Copy</Button><Button onClick={onClose}>Done</Button></>}>
      {script.isPending ? <Skeleton className="h-48 w-full" /> : <pre aria-label="Apps Script" className="max-h-[50vh] overflow-auto rounded-md border border-line bg-surface-overlay p-3 text-xs">{text}</pre>}
    </Dialog>
  );
}

/** Lead feeds: a sheet (or any sender) whose rows the CRM maps to leads in the lead inbox. Marketing admins only. */
export function LeadFeedsTab() {
  const query = useListFeeds();
  const queryClient = useQueryClient();
  const change = useChangeFeed();
  const [editing, setEditing] = useState<Feed | "new" | null>(null);
  const [script, setScript] = useState<Feed | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: getListFeedsQueryKey() });
  if (query.isPending) return <Skeleton className="h-48 w-full" />;
  if (query.isError || !query.data) return <ErrorState title="Lead feeds could not load" action={<Button size="sm" onClick={() => void query.refetch()}>Try again</Button>} />;
  const { feeds, keys } = query.data;

  const toggle = (feed: Feed, enabled: boolean) =>
    change.mutate({ feedId: feed.id, data: { enabled } }, { onSuccess: () => void refresh(), onError: (e) => toast.error(problem(e, "Couldn't change that feed.")) });

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="max-w-prose text-sm text-fg-muted">Each feed turns the rows of a sheet into leads in the lead inbox (Marketing side). Leads wait there for marketing to accept them; nothing is sent. Use one integration key per feed: switching a feed off turns its key off, so anything else using that key stops too.</p>
        <Button size="sm" onClick={() => setEditing("new")}>Add a feed</Button>
      </div>
      {feeds.length === 0 ? <EmptyState title="No lead feeds yet" description="Add one for a sheet that collects leads, then use Make the script." /> : feeds.map((feed) => (
        <section key={feed.id} aria-label={feed.name} className="flex flex-col gap-3 rounded-lg border border-line p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <h3 className="text-base font-medium">{feed.name}</h3>
              <Badge tone={feed.enabled ? "success" : "neutral"}>{feed.enabled ? "On" : "Off"}</Badge>
              {feed.key_revoked && feed.enabled ? <Badge tone="warning">Its key is off</Badge> : null}
            </div>
            <div className="flex items-center gap-2">
              <Switch label={`${feed.name} on or off`} checked={feed.enabled} disabled={change.isPending} onChange={(next) => toggle(feed, next)} />
              <Button size="sm" variant="secondary" onClick={() => setScript(feed)}>Make the script</Button>
              <Button size="sm" variant="secondary" onClick={() => setEditing(feed)}>Edit</Button>
            </div>
          </div>
          <dl className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
            <div><dt className="inline text-fg-muted">Channel: </dt><dd className="inline">{feed.channel}</dd></div>
            <div><dt className="inline text-fg-muted">Form: </dt><dd className="inline">{feed.form}</dd></div>
            <div><dt className="inline text-fg-muted">Key: </dt><dd className="inline">{feed.key_name ?? "None"}{feed.key_prefix ? ` (${feed.key_prefix}…)` : ""}</dd></div>
            <div><dt className="inline text-fg-muted">Sheet: </dt><dd className="inline">{feed.sheet_url ? <a className="text-accent underline" href={feed.sheet_url} target="_blank" rel="noreferrer">Open</a> : "Not linked"}</dd></div>
            {feed.retire_note ? <div className="sm:col-span-2"><dt className="inline text-fg-muted">Retire when: </dt><dd className="inline">{feed.retire_note}</dd></div> : null}
          </dl>
          <div aria-label={`${feed.name} health`} className="rounded-md bg-surface-overlay p-3 text-sm">
            <p>Last row received: {when(feed.health.last_row_at)}. Today: {feed.health.today}. Last 7 days: {feed.health.last_7_days}, rejected {feed.health.rejected_7_days}.</p>
            {feed.health.rejected.length ? (
              <ul className="mt-2 flex flex-col gap-1 text-xs text-fg-muted">
                {feed.health.rejected.map((r, i) => <li key={`${r.at}-${i}`}>{when(r.at)}: {r.row_ref ?? "a row"} was rejected. {r.reason}</li>)}
              </ul>
            ) : null}
          </div>
        </section>
      ))}
      {editing ? <LeadFeedDialog feed={editing === "new" ? null : editing} keys={keys} onClose={() => { setEditing(null); void refresh(); }} /> : null}
      {script ? <ScriptDialog feed={script} onClose={() => setScript(null)} /> : null}
    </div>
  );
}
