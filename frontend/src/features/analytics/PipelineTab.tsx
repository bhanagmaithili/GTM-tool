import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { useGetAnalyticsRisks } from "@/shared/api/generated/analytics/analytics";
import { useGetDealOptions } from "@/shared/api/generated/deals/deals";
import { dealHealth, pipelineBuckets, stageDeals } from "@/shared/api/legacyPerformance";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Button, ErrorState, Skeleton } from "@/shared/ui";
import { compactMoney } from "./charts/delta";
import { StatTile } from "./charts/StatTile";
import { fromBucketed, fromPerformance } from "./dealRows";
import { DrillSheet, type Drill } from "./DrillSheet";
import { deals, stageLabel } from "./labels";
import { DealSizeCheck, RedAlerts, StageAge } from "./PipelineChecks";
import { PipelineShape } from "./PipelineShape";
import { RiskList } from "./RiskList";
import { openPhases, stageNames } from "./stagePhases";
import type { TabProps } from "./tabProps";
import { v2Params } from "./useAnalyticsScope";

const RISKS_SHOWN = 15;

// Risk rules that the Deals board can filter on too.
const BOARD_FILTER: Record<string, [string, string]> = { unanswered: ["engagement", "waiting_on_us"], stuck: ["stalled", "1"], overdue: ["close", "overdue"], no_close_date: ["close", "missing"] };

function boardLink(reason: string, reps: string[]): string {
  const params = new URLSearchParams({ mine: "0" });
  reps.forEach((id) => params.append("owner", id));
  if (BOARD_FILTER[reason]) params.set(...BOARD_FILTER[reason]);
  return `/deals?${params}`;
}

/** The open pipeline now: how big, where it sits, and which deals need a manager. */
export function PipelineTab({ scope, dashboard, loading, error, stale }: TabProps) {
  const [drill, setDrill] = useState<Drill | null>(null);
  const [reason, setReason] = useState("");
  const [everyRisk, setEveryRisk] = useState(false);
  const { data: options } = useGetDealOptions({ query: { staleTime: 5 * 60_000 } });
  const risks = useGetAnalyticsRisks(v2Params(scope), { query: { placeholderData: keepPreviousData } });
  // Red alerts follow the rep filter only when it names one rep, as they always have.
  const oneRep = scope.reps.length === 1 ? scope.reps[0] : undefined;
  const health = useQuery({ queryKey: ["analytics-deal-health", oneRep ?? "team"], queryFn: () => dealHealth(oneRep) });
  const buckets = useQuery({ queryKey: ["analytics-pipeline-buckets"], queryFn: pipelineBuckets });

  if (loading) return <Skeleton className="h-96" />;
  if (error || !dashboard) return <ErrorState title="Couldn't load the pipeline" />;
  const { summary } = dashboard;
  const order = options?.funnel.active ?? [];
  const names = stageNames(options);
  const label = (stage: string | null) => (stage ? (names[stage] ?? stageLabel(stage)) : "—");
  const stageDrill = (stage: string, title: string, reps = scope.reps) =>
    setDrill({
      key: ["stage", stage, reps, scope.geo],
      title,
      subtitle: "Open now",
      columns: ["amount", "daysInStage"],
      load: async () => (await stageDeals(stage, reps, scope.geo)).map(fromPerformance(label)).sort((a, b) => (b.daysInStage ?? 0) - (a.daysInStage ?? 0)),
    });
  const flagged = risks.data?.deals ?? [];
  const atRisk = flagged.reduce((sum, deal) => sum + (deal.value ?? 0), 0);

  return (
    <div className={cn("flex flex-col gap-5 transition-opacity", stale && "opacity-60")}>
      <section aria-label="Open pipeline" className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile
          label="Open pipeline"
          value={compactMoney(summary.pipeline_amount)}
          detail={`${deals(summary.active_deals)} open`}
          hint="Every live deal in an open stage right now, for the AE and geography filters. The period doesn't apply."
        />
        <StatTile
          label="Weighted"
          value={compactMoney(summary.weighted_pipeline_amount)}
          detail={summary.pipeline_amount ? `${Math.round((summary.weighted_pipeline_amount / summary.pipeline_amount) * 100)}% of open` : undefined}
          hint="Each open deal's amount times its stage's probability (Settings → Pipeline), added up."
        />
        <StatTile label="Average deal" value={compactMoney(summary.average_deal_size)} detail="Per open deal" hint="Open pipeline divided by the number of open deals." />
        <StatTile
          label="At risk"
          value={risks.data ? compactMoney(atRisk) : "…"}
          detail={risks.data ? `${formatNumber(flagged.length)} of ${formatNumber(risks.data.open_deals)} open deals` : undefined}
          tone={flagged.length ? "warn" : "default"}
          hint="Open deals any rule in Deals at risk flags: waiting on our reply, stuck, date of meeting passed or missing, untouched for two weeks, or the date pushed twice."
        />
      </section>
      <PipelineShape
        byStage={dashboard.pipeline_by_stage}
        byOwner={dashboard.pipeline_by_owner}
        order={order}
        phases={openPhases(options)}
        names={names}
        onStage={(stage) => stageDrill(stage.key, stageLabel(stage.label))}
        onOwnerPhase={(owner, phase) =>
          setDrill({
            key: ["owner-phase", owner.user_id, phase.key, scope.geo],
            title: `${owner.rep_name}: ${phase.label}`,
            subtitle: "Open now",
            columns: ["amount", "stage", "daysInStage"],
            load: async () => (await Promise.all(phase.stages.map((stage) => stageDeals(stage, [owner.user_id ?? ""], scope.geo)))).flat().map(fromPerformance(label)),
          })
        }
      />
      <RiskList
        risks={risks.data}
        reason={reason}
        onReason={setReason}
        limit={everyRisk ? undefined : RISKS_SHOWN}
        footer={
          <div className="flex flex-wrap items-center justify-between gap-2">
            {flagged.filter((deal) => !reason || deal.reasons.some((r) => r.code === reason)).length > RISKS_SHOWN ? (
              <Button size="sm" variant="ghost" onClick={() => setEveryRisk(!everyRisk)}>
                {everyRisk ? "Show the biggest only" : "Show every flagged deal"}
              </Button>
            ) : (
              <span />
            )}
            <Button asChild size="sm" variant="ghost">
              <Link to={boardLink(reason, scope.reps)}>
                Work them on the Deals board <ArrowRight />
              </Link>
            </Button>
          </div>
        }
      />
      <div className="grid gap-5 xl:grid-cols-2">
        <RedAlerts
          health={health.data}
          note={oneRep ? "This rep · geography doesn't apply" : "Whole team · geography doesn't apply"}
          onOpen={(key, title) =>
            setDrill({
              key: ["red-alert", key, oneRep],
              title,
              subtitle: "Open now",
              columns: ["amount", "daysInStage"],
              rows: (health.data?.red_alert_deals[key] ?? []).map(fromPerformance(label)),
            })
          }
        />
        <StageAge velocity={dashboard.velocity_by_stage} order={order} onStage={(stage) => stageDrill(stage.key, `In ${stageLabel(stage.label)}`)} />
      </div>
      <DealSizeCheck
        buckets={buckets.data}
        onOpen={(which, title) =>
          setDrill({
            key: ["size", which],
            title,
            subtitle: "Whole workspace",
            columns: ["amount", "stage"],
            rows: ((which === "late" ? buckets.data?.low_value_late_stage_deals : buckets.data?.small_avg_deals) ?? []).map(fromBucketed),
          })
        }
      />
      {drill ? <DrillSheet drill={drill} onClose={() => setDrill(null)} /> : null}
    </div>
  );
}
