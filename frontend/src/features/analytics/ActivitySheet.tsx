import { useInfiniteQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { activityRows, type ActivityMetric, type ActivityRow } from "@/shared/api/legacyDrilldowns";
import { datedFilename, downloadCsv, toCsv } from "@/shared/lib/csv";
import { formatDateTime, formatNumber, humanize } from "@/shared/lib/format";
import { Button, Dialog, EmptyState, ErrorState, Skeleton, Tag } from "@/shared/ui";
import { utc } from "./labels";
import { scopeLabel, type AnalyticsScope } from "./useAnalyticsScope";

export interface ActivityDrill {
  metric: ActivityMetric;
  repId: string;
  repName: string;
  title: string;
}

// Older call rows carry no connected flag; these outcomes meant connected then.
const CONNECTED = new Set(["connected", "callback", "answered"]);
const CALL_METRICS = new Set<ActivityMetric>(["calls", "connected_calls", "live_calls"]);

const isConnected = (row: ActivityRow) => row.connected ?? CONNECTED.has((row.call_outcome ?? "").toLowerCase());
const duration = (seconds: number | null) => (seconds ? `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}` : "");
const who = (row: ActivityRow) => row.contact_name || row.contact_email || row.company_name || row.deal_name || "—";

const isCall = (row: ActivityRow) => row.activity_type === "call" || Boolean(row.call_outcome);

function detail(row: ActivityRow): string {
  // The Connected tag already says whether it connected; the outcome adds voicemail, busy and the like.
  const outcome = row.call_outcome && !CONNECTED.has(row.call_outcome.toLowerCase()) ? humanize(row.call_outcome) : "";
  if (isCall(row)) return [outcome, duration(row.call_duration)].filter(Boolean).join(" · ");
  if (row.kind === "meeting") return row.subject || "Meeting";
  return [row.subject, row.direction === "inbound" ? `from ${row.from_email ?? ""}` : row.to_email ? `to ${row.to_email}` : ""].filter(Boolean).join(" · ");
}

function csv(rows: ActivityRow[]) {
  return toCsv([
    ["When (UTC)", "Rep", "Source", "Person", "Email", "Account", "Deal", "AE", "SDR", "Subject", "Outcome", "Duration (s)", "Connected"],
    ...rows.map((r) => [
      r.occurred_at,
      r.rep_name,
      r.source_label ?? r.source,
      r.contact_name,
      r.contact_email,
      r.company_name,
      r.deal_name,
      r.ae_name,
      r.sdr_name,
      r.subject,
      r.call_outcome,
      r.call_duration,
      r.connected === null ? "" : r.connected ? "yes" : "no",
    ]),
  ]);
}

/** The records behind one rep's activity number, newest first, fifty at a time. */
export function ActivitySheet({ drill, scope, onClose }: { drill: ActivityDrill; scope: AnalyticsScope; onClose: () => void }) {
  const [connectedOnly, setConnectedOnly] = useState(false);
  const [expanded, setExpanded] = useState<string | null>(null);
  // "Connected only" asks for the connected calls, so it covers every page, not just the loaded ones.
  const metric: ActivityMetric = connectedOnly && drill.metric === "calls" ? "connected_calls" : drill.metric;
  const query = useInfiniteQuery({
    queryKey: ["analytics-activity", metric, drill.repId, scope],
    queryFn: ({ pageParam }) => activityRows(metric, drill.repId, scope, pageParam),
    initialPageParam: 0,
    getNextPageParam: (last) => (last.has_more ? last.offset + last.limit : undefined),
  });
  const rows = query.data?.pages.flatMap((page) => page.rows) ?? [];
  const calls = drill.metric === "calls";
  const count = `${formatNumber(rows.length)}${query.hasNextPage ? "+" : ""} row${rows.length === 1 ? "" : "s"}`;

  return (
    <Dialog
      open
      side="right"
      className="w-[min(46rem,100vw)]"
      onOpenChange={(open) => !open && onClose()}
      title={drill.title}
      description={query.isLoading ? "Loading…" : `${drill.repName} · ${scopeLabel(scope)} · ${count}`}
      footer={
        <div className="flex w-full flex-wrap items-center justify-between gap-2">
          {calls ? (
            <Button size="sm" variant={connectedOnly ? "primary" : "secondary"} aria-pressed={connectedOnly} onClick={() => setConnectedOnly(!connectedOnly)}>
              Connected only
            </Button>
          ) : (
            <span />
          )}
          <Button disabled={!rows.length} onClick={() => downloadCsv(datedFilename(`${drill.repName}-${metric}`.toLowerCase().replace(/[^a-z0-9]+/g, "-")), csv(rows))}>
            <Download /> Export CSV
          </Button>
        </div>
      }
    >
      {query.isLoading ? (
        <Skeleton className="h-48" />
      ) : query.error ? (
        <ErrorState title="Couldn't load these records" />
      ) : !rows.length ? (
        <EmptyState title="Nothing here" description="No records behind this number for the current filters." />
      ) : (
        <>
          <ul className="divide-y divide-line-subtle">
            {rows.map((row) => (
              <li key={`${row.kind}-${row.id}`} className="py-2.5 text-sm">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="font-medium text-fg">{who(row)}</p>
                    <p className="text-xs text-fg-muted">
                      {[row.source_label ?? (row.source ? humanize(row.source) : ""), row.company_name && row.company_name !== who(row) ? row.company_name : ""]
                        .filter(Boolean)
                        .join(" · ")}
                      {row.deal_id ? (
                        <>
                          {" · "}
                          <Link to={`/deals/${row.deal_id}`} className="hover:underline">
                            {row.deal_name ?? "Deal"}
                          </Link>
                        </>
                      ) : null}
                    </p>
                  </div>
                  <span className="shrink-0 text-xs text-fg-muted tabular-nums">{formatDateTime(utc(row.occurred_at))}</span>
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-muted">
                  {detail(row) ? <span className="min-w-0 truncate">{detail(row)}</span> : null}
                  {CALL_METRICS.has(drill.metric) || row.call_outcome ? (
                    <Tag color={isConnected(row) ? "green" : "gray"}>{isConnected(row) ? "Connected" : "Not connected"}</Tag>
                  ) : null}
                  {row.ae_name ? <span>AE {row.ae_name}</span> : null}
                  {row.sdr_name ? <span>SDR {row.sdr_name}</span> : null}
                  {row.credit_reason ? <span className="italic">{row.credit_reason}</span> : null}
                  {row.email_body ? (
                    <button type="button" className="text-fg hover:underline" onClick={() => setExpanded(expanded === row.id ? null : row.id)}>
                      {`${expanded === row.id ? "Hide" : "Show"} ${isCall(row) ? "note" : "email"}`}
                    </button>
                  ) : null}
                </div>
                {expanded === row.id && row.email_body ? <p className="mt-2 rounded-md bg-surface-raised p-3 text-xs whitespace-pre-wrap text-fg">{row.email_body}</p> : null}
              </li>
            ))}
          </ul>
          {query.hasNextPage ? (
            <div className="flex justify-center py-3">
              <Button size="sm" variant="secondary" disabled={query.isFetchingNextPage} onClick={() => void query.fetchNextPage()}>
                {query.isFetchingNextPage ? "Loading…" : "Load more"}
              </Button>
            </div>
          ) : null}
        </>
      )}
    </Dialog>
  );
}
