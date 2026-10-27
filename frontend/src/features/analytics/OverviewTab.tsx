import { keepPreviousData } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { useGetAnalyticsMovement, useGetAnalyticsOutcomes, useGetAnalyticsRisks } from "@/shared/api/generated/analytics/analytics";
import type { Milestone } from "@/shared/api/legacyDashboard";
import { meetingBucketDeals } from "@/shared/api/legacyDrilldowns";
import { cn } from "@/shared/lib/cn";
import { Button, ErrorState, Skeleton } from "@/shared/ui";
import { fromBucket, fromLine, fromMilestone } from "./dealRows";
import { DrillSheet, type Drill } from "./DrillSheet";
import { Headline } from "./Headline";
import { DEMO_MILESTONES, MILESTONE_INFO } from "./labels";
import { MeetingsBooked } from "./MeetingsBooked";
import { MilestoneJourney } from "./MilestoneJourney";
import { MonthlyTrend } from "./MonthlyTrend";
import { MovementStrip } from "./MovementStrip";
import { RiskList } from "./RiskList";
import type { TabProps } from "./tabProps";
import { previousLabel, scopeLabel, scopeSearch, v2Params } from "./useAnalyticsScope";

/** The Monday brief: what the period produced, what changed, where it stands, and what needs a manager. */
export function OverviewTab({ scope, dashboard, loading, error, stale }: TabProps) {
  const navigate = useNavigate();
  const [drill, setDrill] = useState<Drill | null>(null);
  const params = v2Params(scope);
  const outcomes = useGetAnalyticsOutcomes(params, { query: { placeholderData: keepPreviousData } });
  const movement = useGetAnalyticsMovement(params, { query: { placeholderData: keepPreviousData } });
  const risks = useGetAnalyticsRisks(params, { query: { placeholderData: keepPreviousData } });

  if (loading) return <Skeleton className="h-96" />;
  if (error || !dashboard) return <ErrorState title="Couldn't load the numbers" />;
  const summary = dashboard.summary;
  const label = scopeLabel(scope);
  const search = scopeSearch(scope);

  const openMilestone = (m: Milestone) =>
    setDrill({
      key: ["milestone", m, scope],
      title: MILESTONE_INFO[m].label,
      subtitle: label,
      columns: DEMO_MILESTONES.includes(m) ? ["reachedOn", "meetingDate", "meetingWith"] : ["amount", "reachedOn"],
      rows: summary.milestone_deals.filter((deal) => deal.milestone_key === m).map(fromMilestone),
    });

  return (
    <div className={cn("flex flex-col gap-5 transition-opacity", stale && "opacity-60")}>
      <Headline
        summary={summary}
        outcomes={outcomes.data}
        previousName={previousLabel(scope)}
        onOpenWon={() => openMilestone("closed_won")}
        onOpenCreated={() => {
          const bucket = movement.data?.buckets.find((b) => b.key === "created");
          if (bucket)
            setDrill({
              key: ["created", scope],
              title: "New pipeline",
              subtitle: label,
              columns: ["amount", "stage", "note"],
              noteLabel: "What changed",
              rows: bucket.items.map(fromLine),
            });
        }}
        onOpenPipeline={() => navigate(`/sales-analytics/pipeline${search ? `?${search}` : ""}`)}
      />
      <MovementStrip
        movement={movement.data}
        onOpen={(bucket) =>
          setDrill({
            key: ["movement", bucket.key, scope],
            title: bucket.label,
            subtitle: label,
            columns: ["amount", "stage", "note"],
            noteLabel: "What changed",
            rows: bucket.items.map(fromLine),
          })
        }
      />
      <MilestoneJourney summary={summary} previousName={previousLabel(scope)} onOpen={openMilestone} />
      <div className="grid gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <MeetingsBooked
          totals={dashboard.meeting_bucket_totals}
          onOpen={(bucket, title) =>
            setDrill({
              key: ["bucket", bucket, scope],
              title: `Meetings booked: ${title}`,
              subtitle: label,
              columns: ["meetingDate", "meetingWith"],
              load: async () => (await meetingBucketDeals(bucket, scope)).deals.map(fromBucket),
            })
          }
        />
        <RiskList
          risks={risks.data}
          limit={5}
          footer={
            <Button asChild size="sm" variant="ghost">
              <Link to={`/sales-analytics/pipeline${search ? `?${search}` : ""}`}>
                All deals at risk <ArrowRight />
              </Link>
            </Button>
          }
        />
      </div>
      <MonthlyTrend months={dashboard.monthly_unique_funnel} />
      {drill ? <DrillSheet drill={drill} onClose={() => setDrill(null)} /> : null}
    </div>
  );
}
