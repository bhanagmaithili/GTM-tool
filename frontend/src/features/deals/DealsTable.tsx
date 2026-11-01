import type { ColumnDef, SortingState } from "@tanstack/react-table";
import { useMemo, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { EngagementChip } from "@/features/engagement/EngagementChip";
import { DealMomentum } from "@/features/dealcycle/MomentumMarker";
import { Blinker } from "@/features/intent/HighIntent";
import type { DealCard as Deal, DealOptions } from "@/shared/api/generated/model";
import { isPlainClick } from "@/shared/lib/clicks";
import { formatRelative, humanize } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { colorOf, labelOf } from "@/shared/lib/picklists";
import { DataTable, Person, Tag, type RowSelection, type TagColor } from "@/shared/ui";
import { isPast, shortDate } from "./dealSignals";
import { sortDeals } from "./stageOrder";
import type { DealSort } from "./useDealListState";

const SORT_FOR_COLUMN: Record<string, DealSort> = { name: "name", value: "value", close: "close", age: "age", stage: "stage", updated: "updated" };

interface Props {
  deals: Deal[] | undefined;
  options: DealOptions | undefined;
  sort: DealSort;
  onSort: (sort: DealSort) => void;
  now: Date;
  isLoading: boolean;
  error: unknown;
  onRetry: () => void;
  onOpen: (deal: Deal) => void;
  selection?: RowSelection;
  empty: ReactNode;
}

/** The same deals as the board, as rows: sortable, selectable, every signal in a column. */
export function DealsTable({ deals, options, sort, onSort, now, isLoading, error, onRetry, onOpen, selection, empty }: Props) {
  const rows = useMemo(() => (deals ? sortDeals(deals, sort, options) : undefined), [deals, options, sort]);
  const columns = useMemo<ColumnDef<Deal, unknown>[]>(() => {
    const stage = (id: string) => options?.stages.find((s) => s.id === id);
    // A past date only matters on an open deal.
    const late = (d: Deal) => isPast(d.close_date_est, now) && stage(d.stage)?.group !== "closed";
    return [
      {
        id: "name",
        header: "Deal",
        enableSorting: true,
        meta: { sticky: true, className: "min-w-60" },
        cell: ({ row: { original: d } }) => (
          <span className="flex min-w-0 flex-col py-1">
            <span className="flex min-w-0 items-center gap-1.5">
              {d.blinking ? <Blinker dealId={d.id} title={d.high_intent_title} kind={d.high_intent_kind} /> : null}
              <Link
                to={`/deals/${d.id}`}
                onClick={(event) => {
                  if (!isPlainClick(event)) return;
                  event.preventDefault();
                  onOpen(d);
                }}
                className="truncate font-medium text-fg hover:underline"
              >
                {d.name}
              </Link>
            </span>
            <span className="flex items-center gap-1.5 truncate text-xs text-fg-subtle">
              <DealMomentum dealId={d.id} /> {d.account?.name ?? "No account"}
            </span>
          </span>
        ),
      },
      {
        id: "stage",
        header: "Stage",
        enableSorting: true,
        cell: ({ row: { original: d } }) => (
          <Tag color={(stage(d.stage)?.color as TagColor | undefined) ?? "gray"} dot>
            {stage(d.stage)?.label ?? humanize(d.stage)}
          </Tag>
        ),
      },
      { id: "value", header: "Value", enableSorting: true, meta: { className: "text-right tabular-nums" }, cell: ({ row: { original: d } }) => money(d.value, d.currency) },
      { id: "priority", header: "Priority", cell: ({ row: { original: d } }) => (d.priority ? <Tag color={colorOf(options?.priorities, d.priority)}>{d.priority}</Tag> : <span className="text-fg-subtle">—</span>) },
      { id: "owner", header: "AE", meta: { className: "min-w-32" }, cell: ({ row: { original: d } }) => <Person name={d.owner?.name} /> },
      {
        id: "health",
        header: "Health",
        cell: ({ row: { original: d } }) =>
          d.health ? (
            <Tag color={colorOf(options?.healths, d.health)} dot>
              {labelOf(options?.healths, d.health)}
              {d.health_score !== null ? ` · ${d.health_score}` : ""}
            </Tag>
          ) : (
            <span className="text-fg-subtle">—</span>
          ),
      },
      {
        id: "close",
        header: "Date of meeting",
        enableSorting: true,
        cell: ({ row: { original: d } }) =>
          d.close_date_est ? <span className={late(d) ? "text-danger" : "text-fg"}>{shortDate(d.close_date_est, now)}</span> : <span className="text-fg-subtle">—</span>,
      },
      { id: "age", header: "In stage", enableSorting: true, cell: ({ row: { original: d } }) => <span className={d.stalled ? "font-medium text-warning tabular-nums" : "text-fg-muted tabular-nums"}>{d.days_in_stage}d</span> },
      { id: "next", header: "Next step", meta: { className: "max-w-72" }, cell: ({ row: { original: d } }) => <span className="line-clamp-2 text-fg-muted">{d.next_step ?? "—"}</span> },
      {
        id: "engagement",
        header: "Engagement",
        cell: ({ row: { original: d } }) => (
          <span className="flex items-center gap-1.5 whitespace-nowrap">
            <EngagementChip engagement={d.engagement} now={now} />
            {d.engagement?.last_touch_at ? <span className="text-xs text-fg-subtle">{formatRelative(d.engagement.last_touch_at, now)}</span> : null}
          </span>
        ),
      },
      { id: "updated", header: "Updated", enableSorting: true, cell: ({ row: { original: d } }) => <span className="whitespace-nowrap text-fg-muted">{formatRelative(d.updated_at, now)}</span> },
    ];
  }, [now, onOpen, options]);

  const sorting: SortingState = [{ id: sort, desc: sort === "value" || sort === "age" || sort === "updated" }];
  return (
    <DataTable
      className="flex-1"
      columns={columns}
      rows={rows}
      getRowId={(deal) => deal.id}
      isLoading={isLoading}
      error={error}
      onRetry={onRetry}
      sorting={sorting}
      onSortingChange={([first]) => first && SORT_FOR_COLUMN[first.id] && onSort(SORT_FOR_COLUMN[first.id])}
      onRowClick={onOpen}
      selection={selection}
      empty={empty}
    />
  );
}
