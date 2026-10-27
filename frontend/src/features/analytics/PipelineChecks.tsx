import { Hourglass, Scale, Siren } from "lucide-react";
import type { ReactNode } from "react";

import type { StageVelocity } from "@/shared/api/legacyDashboard";
import type { DealHealth, PipelineBuckets } from "@/shared/api/legacyPerformance";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardBody, CardHeader, Skeleton, Tooltip } from "@/shared/ui";
import { BarList } from "./charts/BarList";
import { StatTile } from "./charts/StatTile";
import { deals, stageLabel } from "./labels";
import { byPipelineOrder } from "./stagePhases";

function Section({ title, icon, hint, note, children }: { title: string; icon: ReactNode; hint: string; note?: string; children: ReactNode }) {
  return (
    <Card className="min-w-0">
      <CardHeader
        className="h-auto min-h-10 flex-wrap gap-y-1 py-1.5"
        title={
          <Tooltip content={hint}>
            <span className="inline-flex items-center gap-2">
              {icon}
              {title}
            </span>
          </Tooltip>
        }
        actions={note ? <span className="text-xs text-fg-muted">{note}</span> : undefined}
      />
      <CardBody>{children}</CardBody>
    </Card>
  );
}

// The classic pipeline report's buckets; the limits come from the server.
const RED_ALERTS = [
  { key: "demo_scheduled", label: "Demo scheduled" },
  { key: "demo_done", label: "Demo done" },
  { key: "qualified_lead", label: "Qualified" },
  { key: "poc_agreed", label: "POC agreed" },
  { key: "poc_wip", label: "POC WIP" },
  { key: "poc_done_and_later", label: "POC done and later" },
];

const span = (days: number) => (days % 7 === 0 ? `${days / 7} weeks` : `${days} days`);

/** Deals longer in a stage than its red-alert limit: one tile per stage, each opening its deals. */
export function RedAlerts({ health, note, onOpen }: { health: DealHealth | undefined; note: string; onOpen: (key: string, title: string) => void }) {
  return (
    <Section
      title="Red alerts"
      icon={<Siren aria-hidden className="size-4 text-fg-muted" />}
      hint="Open deals sitting in a stage longer than its red-alert limit, in calendar days since they entered it. These limits are fixed; the Stuck flag above uses each stage's business-day limit from Settings."
      note={note}
    >
      {!health ? (
        <Skeleton className="h-40" />
      ) : (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          {RED_ALERTS.map(({ key, label }) => {
            const count = health.red_alert_buckets[key] ?? 0;
            const limit = health.red_alert_limits?.[key];
            const title = limit ? `${label} for over ${span(limit)}` : label;
            return (
              <StatTile
                key={key}
                label={label}
                value={formatNumber(count)}
                detail={limit ? `Over ${span(limit)}` : undefined}
                tone={count ? "bad" : "default"}
                onOpen={count ? () => onOpen(key, title) : undefined}
              />
            );
          })}
        </div>
      )}
    </Section>
  );
}

/** How long the open deals in each stage have been sitting there, on average. */
export function StageAge({ velocity, order, onStage }: { velocity: StageVelocity[]; order: string[]; onStage: (stage: StageVelocity) => void }) {
  return (
    <Section
      title="Time in stage"
      icon={<Hourglass aria-hidden className="size-4 text-fg-muted" />}
      hint="Average calendar days the open deals in each stage have sat there since they entered it. Click a stage for its deals, oldest first."
      note="Open now"
    >
      <BarList
        emptyText="No open deals"
        rows={byPipelineOrder(velocity, (stage) => stage.key, order).map((stage) => ({
          key: stage.key,
          label: stageLabel(stage.label),
          value: stage.average_days_in_stage,
          display: `${Math.round(stage.average_days_in_stage)} days`,
          secondary: deals(stage.deal_count),
          hint: `${formatNumber(stage.deal_count)} open deals have spent ${Math.round(stage.average_days_in_stage)} days in ${stageLabel(stage.label)} on average`,
          onOpen: () => onStage(stage),
        }))}
      />
    </Section>
  );
}

/** Two size checks on the whole open pipeline: late-stage deals that are small, and small deals anywhere. */
export function DealSizeCheck({ buckets, onOpen }: { buckets: PipelineBuckets | undefined; onOpen: (which: "late" | "small", title: string) => void }) {
  return (
    <Section
      title="Deal size check"
      icon={<Scale aria-hidden className="size-4 text-fg-muted" />}
      hint="Open deals worth less than the stage suggests. Late stage means POC agreed onward."
      note="Whole workspace · filters don't apply"
    >
      {!buckets ? (
        <Skeleton className="h-24" />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          <StatTile
            label="Late stage under $750K"
            value={formatNumber(buckets.low_value_late_stage_count)}
            detail="POC agreed onward, below $750K"
            onOpen={buckets.low_value_late_stage_count ? () => onOpen("late", "Late stage under $750K") : undefined}
          />
          <StatTile
            label="Small deals"
            value={formatNumber(buckets.small_avg_count)}
            detail="Open from Demo scheduled on, $100K or less"
            onOpen={buckets.small_avg_count ? () => onOpen("small", "Small deals ($100K or less)") : undefined}
          />
        </div>
      )}
    </Section>
  );
}
