import { keepPreviousData } from "@tanstack/react-query";
import { Briefcase, Headset } from "lucide-react";
import { useState } from "react";

import { useGetAnalyticsOutcomes } from "@/shared/api/generated/analytics/analytics";
import type { RepActivity } from "@/shared/api/legacyDashboard";
import { repPipelineDeals, type ActivityMetric } from "@/shared/api/legacyDrilldowns";
import { cn } from "@/shared/lib/cn";
import { useMe } from "@/shared/session/me";
import { ErrorState, Skeleton } from "@/shared/ui";
import { ActivitySheet, type ActivityDrill } from "./ActivitySheet";
import { fromOpenDeal } from "./dealRows";
import { DrillSheet, type Drill } from "./DrillSheet";
import { RepSpotlight } from "./RepSpotlight";
import { Scorecard } from "./Scorecard";
import type { TabProps } from "./tabProps";
import { aeColumns, SDR_COLUMNS } from "./teamColumns";
import { previousLabel, v2Params } from "./useAnalyticsScope";
import { isOwner } from "@/shared/session/roles";

/** Who's driving the numbers: a scorecard per role, then any one rep up close. */
export function TeamTab({ scope, dashboard, loading, error, stale }: TabProps) {
  const { data: me } = useMe();
  const outcomes = useGetAnalyticsOutcomes(v2Params(scope), { query: { placeholderData: keepPreviousData } });
  const [activity, setActivity] = useState<ActivityDrill | null>(null);
  const [drill, setDrill] = useState<Drill | null>(null);

  if (loading) return <Skeleton className="h-96" />;
  if (error || !dashboard) return <ErrorState title="Couldn't load the team's numbers" />;
  // A superadmin's own (developer) account never shows among the reps.
  const superadmin = isOwner(me?.role);
  const reps = dashboard.rep_activity.filter((row) => row.user_id && row.key !== "unassigned" && !(superadmin && isOwner(row.role)));
  const byOwner = new Map((outcomes.data?.by_owner ?? []).map((row) => [row.key, row]));
  const openMetric = (row: RepActivity, metric: ActivityMetric, title: string) => setActivity({ metric, repId: row.user_id, repName: row.rep_name, title });
  // The spotlight opens on the busiest rep, or on the one rep the filter names.
  const spotlight = [...reps].sort(
    (a, b) => Number(scope.reps.length === 1 && b.user_id === scope.reps[0]) - Number(scope.reps.length === 1 && a.user_id === scope.reps[0]) || b.total - a.total,
  );
  const previousName = previousLabel(scope);

  return (
    <div className={cn("flex flex-col gap-5 transition-opacity", stale && "opacity-60")}>
      <Scorecard
        title="SDRs"
        icon={<Headset aria-hidden className="size-4 text-fg-muted" />}
        hint="Reps with the SDR role. Each column says whom it credits; demos count for the deal's SDR. Badges compare with the period before. Click a header to sort, a number for its records."
        rows={reps.filter((row) => row.role === "sdr")}
        columns={SDR_COLUMNS}
        previousName={previousName}
        onMetric={(row, column) => column.metric && openMetric(row, column.metric, column.label)}
      />
      <Scorecard
        title="AEs"
        icon={<Briefcase aria-hidden className="size-4 text-fg-muted" />}
        hint="Reps with the AE role: their outreach, the demos on deals they own, open pipeline now, and what they won in the period. Click a header to sort, a number for its records."
        rows={reps.filter((row) => row.role === "ae")}
        columns={aeColumns(
          (row) => byOwner.get(row.user_id),
          (row) =>
            setDrill({
              key: ["rep-pipeline", row.user_id, scope.geo],
              title: "Open pipeline",
              subtitle: row.rep_name,
              columns: ["amount", "stage"],
              load: async () => (await repPipelineDeals(row.user_id, scope.geo)).map(fromOpenDeal),
            }),
        )}
        previousName={previousName}
        onMetric={(row, column) => column.metric && openMetric(row, column.metric, column.label)}
      />
      <RepSpotlight dashboard={dashboard} reps={spotlight} scope={scope} onMetric={openMetric} onDrill={setDrill} />
      {activity ? <ActivitySheet drill={activity} scope={scope} onClose={() => setActivity(null)} /> : null}
      {drill ? <DrillSheet drill={drill} onClose={() => setDrill(null)} /> : null}
    </div>
  );
}
