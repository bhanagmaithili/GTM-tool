import { keepPreviousData } from "@tanstack/react-query";
import { Coins, Globe, Layers } from "lucide-react";

import { useGetAnalyticsSourcing } from "@/shared/api/generated/analytics/analytics";
import type { AgentRun, MotionRow, SourceRow } from "@/shared/api/generated/model";
import { formatDay, formatNumber } from "@/shared/lib/format";
import { Card, CardHeader, ErrorState, Skeleton } from "@/shared/ui";
import { StatTile } from "../charts/StatTile";
import { v2Params, type AnalyticsScope } from "../useAnalyticsScope";
import { CardTitle } from "./CardTitle";
import { NumberTable, type Column } from "./NumberTable";
import { share } from "./share";

const MOTIONS: Column<MotionRow>[] = [
  { key: "researched", label: "Researched", value: (r) => r.researched },
  { key: "target", label: "Target", hint: "The Sourcing agent's verdict.", value: (r) => r.target, sub: (r) => share(r.target, r.researched, "of researched") },
  { key: "needs", label: "Needs review", value: (r) => r.needs },
  { key: "non", label: "Non-target", value: (r) => r.non },
  { key: "waiting", label: "Waiting", hint: "Waiting for the reviewer.", value: (r) => r.waiting, alert: (r) => r.waiting > 0 },
  { key: "agency", label: "Agency review", value: (r) => r.agency },
  { key: "approved", label: "Reviewed", hint: "Past review: approved, sent to the backlog or set aside.", value: (r) => r.approved },
];

const SOURCES: Column<SourceRow>[] = [
  { key: "n", label: "Accounts", value: (r) => r.n },
  { key: "targets", label: "Target", value: (r) => r.targets, sub: (r) => share(r.targets, r.n, "yield") },
  { key: "fallback", label: "Used Exa", hint: "The listed source gave nothing, so the agent fell back to an Exa search.", value: (r) => r.fallback },
];

const RUNS: Column<AgentRun>[] = [
  { key: "ok", label: "Finished", value: (r) => r.ok },
  { key: "failed", label: "Failed", value: (r) => r.failed, alert: (r) => r.failed > 0 },
  { key: "none", label: "No result", value: (r) => r.no_result, alert: (r) => r.no_result > 0 },
  { key: "exa", label: "Exa searches", value: (r) => r.exa },
  { key: "molt", label: "MoltSets records", value: (r) => r.moltsets },
];

/** For the reviewers: what the Sourcing agent found, where from, what it cost, and what's waiting on them. */
export function SourcingView({ scope }: { scope: AnalyticsScope }) {
  const sourcing = useGetAnalyticsSourcing(v2Params(scope), { query: { placeholderData: keepPreviousData } });
  if (sourcing.isLoading) return <Skeleton className="h-96" />;
  if (sourcing.error || !sourcing.data) return <ErrorState title="Couldn't load sourcing" />;
  const { tiles, motions, sources, runs, older, batches } = sourcing.data;
  return (
    <div data-tour="analytics-sourcing" className="flex flex-col gap-5">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile label="Waiting for review" value={formatNumber(tiles.waiting)} tone={tiles.waiting ? "warn" : "default"} detail={`${formatNumber(tiles.researched)} researched in the period`} />
        <StatTile label="Agency review" value={formatNumber(tiles.agency)} detail="High-intent Agency accounts" />
        <StatTile label="Reviewed" value={formatNumber(tiles.approved + tiles.set_aside)} detail={`${formatNumber(tiles.approved)} approved, ${formatNumber(tiles.set_aside)} set aside`} />
        <StatTile label="Older accounts waiting" value={formatNumber(older.waiting)} tone={older.waiting ? "warn" : "default"} detail="A decision before prospecting" />
      </div>
      <Card className="min-w-0">
        <CardHeader title={<CardTitle icon={<Layers aria-hidden className="size-4 text-fg-muted" />} hint="Accounts researched in the period. Test rows are left out.">By motion</CardTitle>} />
        <NumberTable rows={motions} columns={MOTIONS} total rowKey={(r) => r.motion} first={{ label: "Motion", value: (r) => r.label }} emptyText="Nothing researched in this period" />
      </Card>
      <div className="grid gap-5 xl:grid-cols-2">
        <Card className="min-w-0">
          <CardHeader title={<CardTitle icon={<Globe aria-hidden className="size-4 text-fg-muted" />} hint="Which listed source each researched account came from, and how many turned out to be a target.">Where accounts come from</CardTitle>} />
          <NumberTable rows={sources} columns={SOURCES} rowKey={(r) => r.source} first={{ label: "Source", value: (r) => r.source.replace(/^m(\d)_/, "M$1 ").replace(/_/g, " ") }} emptyText="Nothing researched in this period" />
        </Card>
        <Card className="min-w-0">
          <CardHeader title={<CardTitle icon={<Coins aria-hidden className="size-4 text-fg-muted" />} hint="From each run's own report, for runs started in the period. Test runs left out.">Agent runs and credits</CardTitle>} />
          <NumberTable rows={runs} columns={RUNS} rowKey={(r) => r.slot} first={{ label: "Agent", value: (r) => r.label }} emptyText="No runs in this period" />
        </Card>
      </div>
      <p className="text-xs text-fg-muted">
        Sourcing began on 1 Nov, so there's no yield history before that.{" "}
        {batches.n ? `Older accounts came from ${formatNumber(batches.n)} file uploads between ${formatDay(batches.first)} and ${formatDay(batches.last)}: ${formatNumber(batches.rows)} rows, ${formatNumber(batches.created)} new accounts. ` : ""}
        {tiles.test_left_out ? `${formatNumber(tiles.test_left_out)} test rows are left out of every number here. ` : ""}
        {tiles.set_aside_unresearched ? `${formatNumber(tiles.set_aside_unresearched)} accounts set aside before any research aren't counted as researched.` : ""}
      </p>
    </div>
  );
}
