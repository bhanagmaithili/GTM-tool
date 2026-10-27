import { Download, UserRound } from "lucide-react";
import { useState } from "react";

import type { RepActivity, SalesDashboard } from "@/shared/api/legacyDashboard";
import { meetingBucketDeals, meetingsBookedFrom, repPipelineDeals, type ActivityMetric } from "@/shared/api/legacyDrilldowns";
import { datedFilename, downloadCsv, toCsv } from "@/shared/lib/csv";
import { formatNumber } from "@/shared/lib/format";
import { Button, Select, Tooltip } from "@/shared/ui";
import { compactMoney } from "./charts/delta";
import { StatTile } from "./charts/StatTile";
import { fromBookedFrom, fromBucket, fromOpenDeal } from "./dealRows";
import type { Drill } from "./DrillSheet";
import { deals, MEETING_BUCKETS, type MeetingBucket } from "./labels";
import { RepChannels, type BookedChannel } from "./RepChannels";
import { RepCharts } from "./RepCharts";
import { scopeLabel, type AnalyticsScope } from "./useAnalyticsScope";

// A rep's own count behind each Meetings booked bucket.
const REP_BUCKET: Record<MeetingBucket, keyof RepActivity> = {
  next_1w: "meetings_next_1w",
  next_2w: "meetings_next_2w",
  beyond_2w: "meetings_beyond_2w",
  direct_sql: "direct_sql",
  demo_rescheduled: "demos_rescheduled",
};

function weeklyTarget(quota: SalesDashboard["quota"], rep: RepActivity): number | null {
  if (!quota.configured) return null;
  for (const key of [rep.user_id, rep.role.toLowerCase()]) {
    const value = quota.weekly_targets[key]?.calls_connected;
    if (typeof value === "number" && value > 0) return value;
  }
  return null;
}

interface Props {
  dashboard: SalesDashboard;
  /** The reps to choose from, busiest first. */
  reps: RepActivity[];
  scope: AnalyticsScope;
  onMetric: (rep: RepActivity, metric: ActivityMetric, title: string) => void;
  onDrill: (drill: Drill) => void;
}

/** One rep up close: what they put in on each channel, how it trended, and what it produced. */
export function RepSpotlight({ dashboard, reps, scope, onMetric, onDrill }: Props) {
  const [picked, setPicked] = useState("");
  const rep = reps.find((row) => row.key === picked) ?? reps[0];
  if (!rep) return null;
  const weeks = dashboard.rep_weekly_activity.find((row) => row.key === rep.key)?.weeks ?? [];
  const subtitle = `${rep.rep_name} · ${scopeLabel(scope)}`;
  const booked = (channel: BookedChannel) =>
    onDrill({
      key: ["booked", channel, rep.user_id, scope],
      title: `Meetings booked by ${channel === "LinkedIn" ? "LinkedIn" : channel.toLowerCase()}`,
      subtitle,
      columns: ["meetingWith", "source"],
      load: async () => (await meetingsBookedFrom(channel, rep.user_id, scope)).map(fromBookedFrom),
    });
  const exportWeeks = () =>
    downloadCsv(
      datedFilename(`${rep.rep_name}-activity`.toLowerCase().replace(/[^a-z0-9]+/g, "-")),
      toCsv([
        ["Rep", "Period", "Start", "End", "Emails", "Manual emails", "Instantly emails", "Calls", "Connected calls", "Live calls", "LinkedIn", "Meetings", "Touches"],
        ...weeks.map((w) => [
          rep.rep_name,
          w.label,
          w.week_start,
          w.week_end,
          w.emails,
          w.manual_emails,
          w.instantly_emails,
          w.calls,
          w.connected_calls,
          w.live_calls,
          w.linkedin_reachouts,
          w.meetings,
          w.total,
        ]),
      ]),
    );

  return (
    <section aria-label="Rep spotlight" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <h2 className="inline-flex items-center gap-2 text-sm font-medium text-fg">
          <UserRound aria-hidden className="size-4 text-fg-muted" /> Rep spotlight
        </h2>
        <Select aria-label="Rep" value={rep.key} onChange={(event) => setPicked(event.target.value)} className="w-56">
          {reps.map((row) => (
            <option key={row.key} value={row.key}>
              {`${row.rep_name} · ${row.role.toUpperCase()}`}
            </option>
          ))}
        </Select>
        <Tooltip content="Contacts whose SDR is this rep (or, if none, whom they own), and how many of those have a phone number. All time; the filters don't apply.">
          <span className="text-sm text-fg-muted">{`${formatNumber(rep.total_prospects)} prospects · ${formatNumber(rep.total_mobile_numbers)} with a number`}</span>
        </Tooltip>
        <Button size="sm" variant="ghost" className="ml-auto" disabled={!weeks.length} onClick={exportWeeks}>
          <Download /> CSV
        </Button>
      </div>
      <RepChannels totals={rep} onMetric={(metric, title) => onMetric(rep, metric, title)} onBooked={booked} />
      <RepCharts weeks={weeks} granularity={dashboard.activity_bucket_granularity} target={weeklyTarget(dashboard.quota, rep)} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <StatTile
          label="Open pipeline"
          value={compactMoney(rep.pipeline_amount)}
          detail={`${deals(rep.active_deals)} as AE`}
          hint="Open deals this rep owns as AE right now, in the page's geography."
          onOpen={
            rep.pipeline_amount
              ? () =>
                  onDrill({
                    key: ["rep-pipeline", rep.user_id, scope.geo],
                    title: "Open pipeline",
                    subtitle: rep.rep_name,
                    columns: ["amount", "stage"],
                    load: async () => (await repPipelineDeals(rep.user_id, scope.geo)).map(fromOpenDeal),
                  })
              : undefined
          }
        />
        {MEETING_BUCKETS.map((bucket) => {
          const count = Number(rep[REP_BUCKET[bucket.key]]) || 0;
          return (
            <StatTile
              key={bucket.key}
              label={bucket.label}
              value={formatNumber(count)}
              detail="Demos booked, as AE or SDR"
              hint={bucket.hint}
              onOpen={
                count
                  ? () =>
                      onDrill({
                        key: ["rep-bucket", bucket.key, rep.user_id, scope],
                        title: `Meetings booked: ${bucket.label}`,
                        subtitle,
                        columns: ["meetingDate", "meetingWith"],
                        load: async () => (await meetingBucketDeals(bucket.key, scope, [rep.user_id])).deals.map(fromBucket),
                      })
                  : undefined
              }
            />
          );
        })}
      </div>
      <p className="text-xs text-fg-muted">
        Emails count for the mailbox that sent them; calls and LinkedIn logged by hand for whoever logged them; Aircall calls and email opens for the deal&apos;s or contact&apos;s
        owner.
      </p>
    </section>
  );
}
