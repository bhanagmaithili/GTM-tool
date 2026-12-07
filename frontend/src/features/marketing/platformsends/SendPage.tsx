import { ArrowLeft, Send } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { ApiError } from "@/shared/api/http";
import { formatDate } from "@/shared/lib/format";
import { Button, Card, Dialog, EmptyState, ErrorState, IconMark, Page, PageHeader, Skeleton, Tag, Toolbar, toast } from "@/shared/ui";
import { EventMapping } from "./EventMapping";
import { type Status, useBuild, useHold, useRows, useSend, useSummary } from "./sendsApi";

const COLOR: Record<Status, "gray" | "amber" | "green" | "red" | "blue"> = { pending: "amber", held: "gray", sent: "green", failed: "red", skipped: "gray" };
const LABEL: Record<Status, string> = { pending: "Ready", held: "Held back", sent: "Sent", failed: "Failed", skipped: "Skipped" };
const money = (v: string) => Number(v).toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "That did not work. Try again.");

/** Marketing > Workflows > Send to platforms: the conversion events built from the stages people reached, one list per ad platform. A person unticks any row to hold it back, then clicks Send for the platform. Nothing is sent until that click, and a sent row is never sent twice.
 * A platform that is not connected fails the rows with the reason and keeps them. */
export default function SendPage() {
  const summary = useSummary();
  const build = useBuild();
  const hold = useHold();
  const send = useSend();
  const [params] = useSearchParams();  // a bell opens the platform itself: ?platform=linkedin, ?view=mapping
  const [platform, setPlatform] = useState(params.get("platform") ?? "google_ads");
  const [asking, setAsking] = useState(false);
  const [view, setView] = useState<"events" | "mapping">(params.get("view") === "mapping" ? "mapping" : "events");
  const rows = useRows(platform);
  const current = summary.data?.platforms.find((p) => p.key === platform);
  const canSend = summary.data?.can_send ?? false;
  const ready = current?.counts.pending ?? 0;
  const retry = current?.counts.failed ?? 0;
  const go = () => send.mutate(platform, {
    onSuccess: (r) => { setAsking(false); toast[r.failed ? "error" : "success"](r.connected ? `${r.sent} sent, ${r.failed} failed, ${r.skipped} skipped.` : `${current?.label} is not connected: ${r.failed} kept, nothing was sent.`); },
    onError: (e) => { setAsking(false); toast.error(why(e)); },
  });
  return (
    <Page>
      <PageHeader
        icon={<IconMark><Send /></IconMark>}
        eyebrow={<Link to="/marketing" className="inline-flex items-center gap-1 font-medium text-fg hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"><ArrowLeft className="size-3.5" /> Back</Link>}
        title="Send to platforms"
        description="When a person from a paid channel reaches MQL, SQL, Opportunity or Closed won, the event goes back to the ad platform they came from. A row is built each morning; you review it and click Send."
        actions={canSend ? <Button variant="secondary" loading={build.isPending} onClick={() => build.mutate(undefined, { onSuccess: (r) => toast.success(r.added ? `${r.added} new events built.` : "Nothing new to build."), onError: (e) => toast.error(why(e)) })}>Build now</Button> : undefined}
      />
      <Toolbar>
        <Button size="sm" variant={view === "events" ? "primary" : "secondary"} onClick={() => setView("events")}>Events</Button>
        <Button size="sm" variant={view === "mapping" ? "primary" : "secondary"} onClick={() => setView("mapping")}>Event mapping</Button>
        {view === "events" ? (summary.data?.platforms ?? []).map((p) => {
          const open = p.counts.pending + p.counts.failed;
          return <Button key={p.key} size="sm" variant={platform === p.key ? "primary" : "secondary"} onClick={() => setPlatform(p.key)}>{p.label}{open ? ` ${open}` : ""}</Button>;
        }) : null}
      </Toolbar>
      <div className="flex flex-col gap-4 p-4 md:p-6">
        {view === "mapping" ? <EventMapping /> : summary.error ? <ErrorState title="Send to platforms could not be loaded" /> : !summary.data ? <Skeleton className="h-48" /> : (
          <>
            {current && !current.connected ? <Card className="p-3 text-sm"><Tag color="amber">Not connected</Tag> {current.label} is not connected yet, so Send keeps each row as Failed with the reason. Nothing is lost and nothing is sent.</Card> : null}
            <div className="flex flex-wrap items-center gap-2">
              <Button disabled={!canSend || (!ready && !retry)} onClick={() => setAsking(true)}>Send {ready + retry} to {current?.label}</Button>
              {!canSend ? <span className="text-xs text-fg-muted">Sending is for the people named for it and the marketing admin.</span> : <span className="text-xs text-fg-muted">Untick a row to hold it back. Failed rows are tried again.</span>}
            </div>
            {rows.error ? <ErrorState title="The events could not be loaded" /> : !rows.data ? <Skeleton className="h-32" /> : !rows.data.items.length ? <EmptyState title="Nothing to send" description="A row appears when a paid-channel person reaches a stage." /> : (
              <Card>
                <table className="w-full text-sm">
                  <thead><tr className="text-left text-xs text-fg-muted"><th className="px-4 py-2">Send</th><th>Person</th><th>Event</th><th className="text-right">Value</th><th>Matched on</th><th>When</th><th className="pr-4">State</th></tr></thead>
                  <tbody>
                    {rows.data.items.map((r) => (
                      <tr key={r.id} className="border-t border-line-subtle align-top">
                        <td className="px-4 py-2"><input type="checkbox" aria-label={`Send ${r.person}: ${r.stage_label}`} checked={r.status === "pending" || r.status === "failed" || r.status === "sent"} disabled={!canSend || !["pending", "held", "failed"].includes(r.status) || hold.isPending} onChange={(e) => hold.mutate({ id: r.id, held: !e.target.checked }, { onError: (err) => toast.error(why(err)) })} /></td>
                        <td className="py-2"><div className="font-medium">{r.person}</div><div className="text-xs text-fg-muted">{r.company ?? ""}</div></td>
                        <td className="py-2">{r.stage_label}</td>
                        <td className="py-2 text-right tabular-nums">{money(r.value)}</td>
                        <td className="py-2 text-xs text-fg-muted">{r.identifier_kind === "click_id" ? "Click ID" : r.identifier_kind === "email_hash" ? "Hashed email" : "Nothing"} {r.identifier}</td>
                        <td className="py-2 text-xs text-fg-muted">{formatDate(r.event_time)}</td>
                        <td className="py-2 pr-4"><Tag color={COLOR[r.status]}>{LABEL[r.status]}</Tag>{r.reason ? <div className="text-xs text-fg-muted">{r.reason}</div> : null}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            )}
          </>
        )}
      </div>
      <Dialog open={asking} onOpenChange={setAsking} title={`Send to ${current?.label ?? "the platform"}?`} description={`${ready + retry} events will be sent. Rows you unticked stay behind. A sent row is never sent twice.`}
        footer={<><Button variant="secondary" size="sm" onClick={() => setAsking(false)}>Cancel</Button><Button size="sm" loading={send.isPending} onClick={go}>Send</Button></>}>
        <p className="text-sm text-fg-muted">{current?.connected ? "These go to the platform now." : "This platform is not connected, so the rows will be kept as Failed with the reason."}</p>
      </Dialog>
    </Page>
  );
}
