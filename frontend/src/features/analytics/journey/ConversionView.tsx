import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { DoorOpen } from "lucide-react";
import { useState } from "react";

import { useGetAnalyticsCohorts, useGetAnalyticsOutcomes } from "@/shared/api/generated/analytics/analytics";
import { useGetDealOptions } from "@/shared/api/generated/deals/deals";
import type { Exit } from "@/shared/api/generated/model";
import { funnel, spilledDeals, transitionDeals, type FunnelPeriod } from "@/shared/api/legacyPerformance";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardHeader, Skeleton } from "@/shared/ui";
import { BarList } from "../charts/BarList";
import { CohortTable } from "../CohortTable";
import { fromPerformance } from "../dealRows";
import { DrillSheet, type Drill } from "../DrillSheet";
import { stageLabel } from "../labels";
import { SourceTable } from "../SourceTable";
import { StageFlow } from "../StageFlow";
import { stageNames } from "../stagePhases";
import { isCustom, scopeLabel, v2Params, ALL_TIME, type AnalyticsScope } from "../useAnalyticsScope";
import { CardTitle } from "./CardTitle";

const THREE_YEARS = 1096;
const isoDay = (day: Date) => day.toLocaleDateString("en-CA");

/** The classic stage moves take dates, so the period's presets become them here. */
function periodOf(scope: AnalyticsScope, oneRep: string | undefined): FunnelPeriod {
  if (isCustom(scope)) return { period: "custom", customStart: scope.from, customEnd: scope.to, repId: oneRep };
  const start = new Date();
  start.setDate(start.getDate() - (Math.min(scope.windowDays >= ALL_TIME ? THREE_YEARS : scope.windowDays, THREE_YEARS) - 1));
  return { period: "custom", customStart: isoDay(start), customEnd: isoDay(new Date()), repId: oneRep };
}

function Exits({ exits }: { exits: Exit[] | undefined }) {
  return (
    <Card className="min-w-0">
      <CardHeader
        title={
          <CardTitle
            icon={<DoorOpen aria-hidden className="size-4 text-fg-muted" />}
            hint="Deals created in these months that ended without a win: the furthest stage each reached, and the stage it ended in. Lost, disqualified and parked alike."
          >
            Where deals drop out
          </CardTitle>
        }
      />
      <div className="px-2 py-2">
        {!exits ? (
          <Skeleton className="h-40" />
        ) : (
          <BarList
            tone="danger"
            emptyText="No deal dropped out"
            rows={[...exits]
              .sort((a, b) => b.deals - a.deals)
              .slice(0, 8)
              .map((exit) => ({
                key: `${exit.after}-${exit.stage}`,
                label: `${stageLabel(exit.after_label)} → ${stageLabel(exit.stage_label)}`,
                value: exit.deals,
                display: formatNumber(exit.deals),
                hint: `${formatNumber(exit.deals)} deals reached ${stageLabel(exit.after_label)}, then ended in ${stageLabel(exit.stage_label)}`,
              }))}
          />
        )}
      </div>
    </Card>
  );
}

/** Where deals convert and where they leak: one group followed over time, win rate by source, and the period's stage moves. */
export function ConversionView({ scope }: { scope: AnalyticsScope }) {
  const [months, setMonths] = useState(6);
  const [drill, setDrill] = useState<Drill | null>(null);
  const { data: options } = useGetDealOptions({ query: { staleTime: 5 * 60_000 } });
  const params = v2Params(scope);
  const cohorts = useGetAnalyticsCohorts({ ...params, months }, { query: { placeholderData: keepPreviousData } });
  const outcomes = useGetAnalyticsOutcomes(params, { query: { placeholderData: keepPreviousData } });
  const oneRep = scope.reps.length === 1 ? scope.reps[0] : undefined;
  const period = periodOf(scope, oneRep);
  const flow = useQuery({ queryKey: ["analytics-funnel", period], queryFn: () => funnel(period), placeholderData: keepPreviousData });
  const names = stageNames(options);
  const label = (stage: string | null) => (stage ? (names[stage] ?? stageLabel(stage)) : "—");
  const subtitle = scopeLabel(scope);
  return (
    <div data-tour="analytics-conversion" className="flex flex-col gap-5">
      <CohortTable cohorts={cohorts.data} months={months} onMonths={setMonths} />
      <div className="grid gap-5 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <SourceTable
          title="Win rate by source"
          column="Source"
          hint="For each deal source: pipeline created in the period, deals won, and the win rate of deals that ended in it (won ÷ won + lost, with the counts). Greyed rates rest on fewer than ten deals."
          rows={outcomes.data?.by_source}
        />
        <Exits exits={cohorts.data?.exits} />
      </div>
      <StageFlow
        funnel={flow.data}
        label={label}
        note={`${oneRep ? "This rep" : scope.reps.length > 1 ? "Whole team (pick one rep to narrow)" : "Whole team"} · geography doesn't apply`}
        onStep={(row) =>
          setDrill({
            key: ["step", row.from_stage, row.to_stage, row.is_overall, period],
            title: row.is_overall ? "Every stage move" : `${label(row.from_stage)} → ${label(row.to_stage)}`,
            subtitle,
            columns: ["amount", "stage", "move"],
            load: async () => (await transitionDeals(period, row)).map(fromPerformance(label)),
          })
        }
        onExit={(stage) =>
          setDrill({ key: ["exit", stage, period], title: `Moved to ${label(stage)}`, subtitle, columns: ["amount", "stage", "move"], load: async () => (await spilledDeals(period, stage)).map(fromPerformance(label)) })
        }
      />
      {drill ? <DrillSheet drill={drill} onClose={() => setDrill(null)} /> : null}
    </div>
  );
}
