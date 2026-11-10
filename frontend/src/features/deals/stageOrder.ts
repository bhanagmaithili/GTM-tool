import type { DealCard, DealOptions } from "@/shared/api/generated/model";
import { humanize } from "@/shared/lib/format";
import type { TagColor } from "@/shared/ui";
import type { DealSort } from "./useDealListState";

interface Column {
  id: string;
  label: string;
  color: TagColor;
  closed: boolean;
  /** A stage deals still sit in that the workspace no longer lists. */
  ghost?: boolean;
}

/** On a Partnerships page a deal in a stage that isn't a partner stage is flagged "Needs a stage": it's never a lane of its own. */
export function boardColumns(options: DealOptions | undefined, deals: DealCard[], onlyStages: string[], partner = false): Column[] {
  const configured: Column[] = (options?.stages ?? []).map((stage) => ({ id: stage.id, label: stage.label, color: stage.color as TagColor, closed: stage.group === "closed" }));
  const known = new Set(configured.map((column) => column.id));
  const ghosts = [...new Set(deals.map((deal) => deal.stage).filter((stage) => !known.has(stage)))].map((stage) => ({
    id: stage,
    label: partner ? `Needs a stage: ${humanize(stage)}` : humanize(stage),
    color: "gray" as TagColor,
    closed: false,
    ghost: true,
  }));
  const all = [...configured.filter((column) => !column.closed), ...ghosts, ...configured.filter((column) => column.closed)];
  return onlyStages.length ? all.filter((column) => onlyStages.includes(column.id)) : all;
}

/** Each stage's place in the pipeline, for sorting; unlisted stages sort last. */
export function stageOrder(options: DealOptions | undefined): (stage: string) => number {
  const index = new Map((options?.stages ?? []).map((stage, at) => [stage.id, at]));
  return (stage) => index.get(stage) ?? Number.MAX_SAFE_INTEGER;
}

export function sortDeals(deals: DealCard[], sort: DealSort, options: DealOptions | undefined): DealCard[] {
  const order = stageOrder(options);
  const time = (value: string | null) => (value ? new Date(value).getTime() : Number.POSITIVE_INFINITY);
  const by: Record<DealSort, (a: DealCard, b: DealCard) => number> = {
    stage: (a, b) => order(a.stage) - order(b.stage) || time(a.close_date_est) - time(b.close_date_est),
    close: (a, b) => time(a.close_date_est) - time(b.close_date_est),
    value: (a, b) => (b.value ?? -1) - (a.value ?? -1),
    age: (a, b) => b.days_in_stage - a.days_in_stage,
    updated: (a, b) => b.updated_at.localeCompare(a.updated_at),
    name: (a, b) => a.name.localeCompare(b.name),
  };
  return [...deals].sort(by[sort]);
}
