import { Grid3x3 } from "lucide-react";

import type { Cohort, Cohorts } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Card, CardHeader, Segmented, Skeleton, Tag, Tooltip } from "@/shared/ui";
import { SMALL_BASE } from "./charts/delta";
import { stageLabel } from "./labels";

// One hue, light to dark: the share of deals that made it from the step before.
function shade(pct: number | null | undefined): string {
  if (pct === null || pct === undefined) return "";
  if (pct >= 80) return "bg-accent/30";
  if (pct >= 60) return "bg-accent/20";
  if (pct >= 40) return "bg-accent/12";
  if (pct >= 20) return "bg-accent/6";
  return "";
}

const days = (value: number | null | undefined) => (value === null || value === undefined ? "—" : `${Math.round(value)}d`);

function Row({ cohort, total }: { cohort: Cohort; total?: boolean }) {
  return (
    <tr className={cn(total && "border-t-2 border-line font-medium", cohort.young && "text-fg-muted")}>
      <th scope="row" className="sticky left-0 bg-surface px-2 py-1.5 text-left font-normal whitespace-nowrap">
        <span className={cn(total ? "font-medium text-fg" : "text-fg")}>{cohort.label}</span>
        {cohort.young ? (
          <Tooltip content="Younger than the typical time to win: these deals are still moving, so their numbers will grow.">
            <span className="ml-1.5">
              <Tag color="gray">Young</Tag>
            </span>
          </Tooltip>
        ) : null}
      </th>
      <td className="px-2 py-1.5 text-right tabular-nums">{formatNumber(cohort.deals)}</td>
      {cohort.steps.map((step) => {
        const small = step.conversion.of < SMALL_BASE;
        return (
          <td key={step.key} className={cn("px-2 py-1.5 text-right tabular-nums", shade(step.conversion.pct))}>
            <Tooltip
              content={`${step.reached} of ${step.conversion.of} reached ${stageLabel(step.label)}${step.conversion.pct === null ? "" : ` (${step.conversion.pct}%)`} · median ${days(step.median_days)} from creation${small ? " · small sample" : ""}`}
            >
              <span className="flex flex-col items-end leading-tight">
                <span className="text-fg">{formatNumber(step.reached)}</span>
                <span className={cn("text-xs", small ? "text-fg-subtle" : "text-fg-muted")}>{step.conversion.pct === null ? "—" : `${Math.round(step.conversion.pct)}%`}</span>
              </span>
            </Tooltip>
          </td>
        );
      })}
      <td className="px-2 py-1.5 text-right text-fg-muted tabular-nums">{formatNumber(cohort.lost)}</td>
      <td className="px-2 py-1.5 text-right text-fg-muted tabular-nums">{formatNumber(cohort.open)}</td>
    </tr>
  );
}

interface Props {
  cohorts: Cohorts | undefined;
  months: number;
  onMonths: (months: number) => void;
}

/** Deals by the month they were created, followed to every stage they've reached: the real conversion, month by month. */
export function CohortTable({ cohorts, months, onMonths }: Props) {
  const typical = cohorts?.typical_days_to_win;
  return (
    <Card className="min-w-0">
      <CardHeader
        className="h-auto min-h-10 flex-wrap gap-y-1.5 py-1.5"
        title={
          <Tooltip
            content={`Deals grouped by the month they were created and followed to every stage they've reached since; a skipped stage counts as passed. Each cell: how many reached the stage, and the share of those that reached the step before. Months younger than the typical ${typical ? `${Math.round(typical)} days` : "time"} to win are marked Young. The period filter doesn't apply.`}
          >
            <span className="inline-flex items-center gap-2">
              <Grid3x3 aria-hidden className="size-4 text-fg-muted" /> Conversion by month created
            </span>
          </Tooltip>
        }
        actions={
          <Segmented
            label="Months"
            options={[
              { value: "6", label: "6 months" },
              { value: "12", label: "12 months" },
            ]}
            value={String(months)}
            onChange={(value) => onMonths(Number(value))}
          />
        }
      />
      {!cohorts ? (
        <Skeleton className="m-4 h-56" />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[48rem] text-sm">
            <thead>
              <tr className="border-b border-line-subtle text-xs text-fg-muted">
                <th className="sticky left-0 bg-surface px-2 py-1.5 text-left font-medium">Created</th>
                <th className="px-2 py-1.5 text-right font-medium">Deals</th>
                {cohorts.labels.map((label, index) => (
                  <th key={cohorts.steps[index]} className="px-2 py-1.5 text-right font-medium">
                    {stageLabel(label)}
                  </th>
                ))}
                <th className="px-2 py-1.5 text-right font-medium">Lost</th>
                <th className="px-2 py-1.5 text-right font-medium">Open</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle">
              {cohorts.cohorts.map((cohort) => (
                <Row key={cohort.month} cohort={cohort} />
              ))}
              <Row cohort={cohorts.total} total />
              <tr className="text-xs text-fg-muted">
                <th scope="row" className="sticky left-0 bg-surface px-2 py-1.5 text-left font-normal">
                  Median days from creation
                </th>
                <td />
                {cohorts.total.steps.map((step) => (
                  <td key={step.key} className="px-2 py-1.5 text-right tabular-nums">
                    {days(step.median_days)}
                  </td>
                ))}
                <td colSpan={2} />
              </tr>
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
