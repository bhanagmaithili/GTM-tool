import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
  type RowData,
  type SortingState,
} from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight } from "lucide-react";
import { Fragment, type MouseEvent, type ReactNode } from "react";

import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Button } from "./button";
import { EmptyState, ErrorState, Skeleton } from "./feedback";
import { useFirstPaint } from "./motion";

declare module "@tanstack/react-table" {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  interface ColumnMeta<TData extends RowData, TValue> {
    /** Classes for this column's header and cells: width, alignment. */
    className?: string;
    /** Keep this column in view while the table scrolls sideways (the record's name). */
    sticky?: boolean;
    /** Keeps the column at the right edge on wide screens, for actions a wide table would scroll away. */
    stickyEnd?: boolean;
  }
}

// Uneven skeleton bars read as text still loading, not as a grid.
const SKELETON_WIDTHS = ["w-3/4", "w-1/2", "w-2/3", "w-2/5"];

// Clicks on controls inside a row (inline editors, links, checkboxes) don't open the row.
const INTERACTIVE = "a, button, input, select, textarea, label, [role='checkbox'], [role='combobox'], [data-row-action]";

export interface RowSelection {
  selected: ReadonlySet<string>;
  onChange: (selected: Set<string>) => void;
}

interface DataTableProps<Row> {
  columns: ColumnDef<Row, unknown>[];
  rows: Row[] | undefined;
  getRowId: (row: Row) => string;
  isLoading?: boolean;
  error?: unknown;
  onRetry?: () => void;
  empty?: ReactNode;
  /** Server-side sorting: the table only reports clicks. */
  sorting?: SortingState;
  onSortingChange?: (sorting: SortingState) => void;
  onRowClick?: (row: Row) => void;
  selection?: RowSelection;
  /** Extra classes per row: a tint for what it is, a ring for where the keyboard is. */
  rowClassName?: (row: Row) => string | undefined;
  /** Opens in place under a row, across the full width of the table. */
  renderExpanded?: (row: Row) => ReactNode;
  skeletonRows?: number;
  className?: string;
}

export function Checkbox({ checked, indeterminate, label, onChange }: { checked: boolean; indeterminate?: boolean; label: string; onChange: (checked: boolean) => void }) {
  return (
    <input
      type="checkbox"
      aria-label={label}
      checked={checked}
      ref={(element) => {
        if (element) element.indeterminate = Boolean(indeterminate);
      }}
      onChange={(event) => onChange(event.target.checked)}
      className="size-3.5 cursor-pointer rounded accent-accent"
    />
  );
}

export function DataTable<Row>({
  columns,
  rows,
  getRowId,
  isLoading,
  error,
  onRetry,
  empty,
  sorting = [],
  onSortingChange,
  onRowClick,
  selection,
  rowClassName,
  renderExpanded,
  skeletonRows = 10,
  className,
}: DataTableProps<Row>) {
  const table = useReactTable({
    data: rows ?? [],
    columns,
    getRowId,
    state: { sorting },
    manualSorting: true,
    enableSortingRemoval: false,
    onSortingChange: (updater) => onSortingChange?.(typeof updater === "function" ? updater(sorting) : updater),
    getCoreRowModel: getCoreRowModel(),
  });
  const entering = useFirstPaint(!isLoading && !error && Boolean(rows?.length));

  if (error) {
    return (
      <ErrorState
        title="Couldn't load this list"
        description="Nothing was changed. Try again in a moment."
        action={onRetry ? <Button onClick={onRetry}>Try again</Button> : undefined}
      />
    );
  }

  const ids = (rows ?? []).map(getRowId);
  const selectedHere = selection ? ids.filter((id) => selection.selected.has(id)).length : 0;
  const toggleAll = (on: boolean) => {
    if (!selection) return;
    const next = new Set(selection.selected);
    for (const id of ids) {
      if (on) next.add(id);
      else next.delete(id);
    }
    selection.onChange(next);
  };
  const toggleOne = (id: string, on: boolean) => {
    if (!selection) return;
    const next = new Set(selection.selected);
    if (on) next.add(id);
    else next.delete(id);
    selection.onChange(next);
  };
  const handleRowClick = (row: Row) => (event: MouseEvent<HTMLTableRowElement>) => {
    if ((event.target as HTMLElement).closest(INTERACTIVE)) return;
    onRowClick?.(row);
  };

  return (
    <div className={cn("@container min-h-0 overflow-auto", className)}>
      <table className="w-full border-separate border-spacing-0 text-sm">
        <thead className="sticky top-0 z-10">
          {table.getHeaderGroups().map((group) => (
            <tr key={group.id}>
              {selection ? (
                <th scope="col" className="sticky left-0 z-20 w-9 min-w-9 border-b-2 border-accent/20 bg-surface-raised py-0 pr-1 pl-4 text-left motion-scroll-lift">
                  <Checkbox
                    label="Select all rows on this page"
                    checked={ids.length > 0 && selectedHere === ids.length}
                    indeterminate={selectedHere > 0 && selectedHere < ids.length}
                    onChange={toggleAll}
                  />
                </th>
              ) : null}
              {group.headers.map((header) => {
                const sorted = header.column.getIsSorted();
                const label = flexRender(header.column.columnDef.header, header.getContext());
                return (
                  <th
                    key={header.id}
                    scope="col"
                    aria-sort={sorted === "asc" ? "ascending" : sorted === "desc" ? "descending" : undefined}
                    className={cn(
                      "h-8 border-b-2 border-accent/20 bg-surface-raised px-3 text-left text-xs font-semibold whitespace-nowrap text-fg-muted motion-scroll-lift",
                      header.column.columnDef.meta?.sticky && cn("sticky z-20", selection ? "left-9" : "left-0"),
                      header.column.columnDef.meta?.stickyEnd && "lg:sticky lg:right-0 lg:z-20 lg:border-l",
                      header.column.columnDef.meta?.className,
                    )}
                  >
                    {header.column.getCanSort() ? (
                      <button
                        type="button"
                        onClick={header.column.getToggleSortingHandler()}
                        className="-mx-1 inline-flex items-center gap-1 rounded px-1 py-0.5 transition-colors duration-(--ui-duration-fast) hover:bg-surface-overlay hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                      >
                        {label}
                        {sorted === "asc" ? <ArrowUp className="size-3" /> : null}
                        {sorted === "desc" ? <ArrowDown className="size-3" /> : null}
                      </button>
                    ) : (
                      label
                    )}
                  </th>
                );
              })}
            </tr>
          ))}
        </thead>
        {/* Rows rise in on the table's first paint with data; a refetch, a filter or a new page just swaps them. */}
        <tbody className={entering ? "motion-stagger" : undefined}>
          {isLoading
            ? Array.from({ length: skeletonRows }, (_, index) => (
                <tr key={index}>
                  {selection ? <td className="h-10 border-b border-line-subtle pl-4" /> : null}
                  {columns.map((_, cell) => (
                    <td key={cell} className="h-10 border-b border-line-subtle px-3">
                      <Skeleton className={cn("h-3.5", SKELETON_WIDTHS[(index + cell) % SKELETON_WIDTHS.length])} />
                    </td>
                  ))}
                </tr>
              ))
            : table.getRowModel().rows.map((row) => {
                const isSelected = selection?.selected.has(row.id) ?? false;
                const expanded = renderExpanded?.(row.original);
                return (
                  <Fragment key={row.id}>
                  <tr
                    aria-selected={selection ? isSelected : undefined}
                    data-row-id={row.id}
                    onClick={onRowClick ? handleRowClick(row.original) : undefined}
                    className={cn(
                      // Hover lands at once and fades as the pointer leaves.
                      "group/row bg-surface transition-colors duration-(--ui-duration-base) hover:duration-0",
                      isSelected ? "bg-selected" : onRowClick && "hover:bg-surface-hover",
                      onRowClick && "cursor-pointer",
                      rowClassName?.(row.original),
                    )}
                  >
                    {selection ? (
                      <td className="sticky left-0 z-[1] h-10 min-w-9 border-b border-line-subtle bg-inherit pr-1 pl-4">
                        <Checkbox label="Select row" checked={isSelected} onChange={(on) => toggleOne(row.id, on)} />
                      </td>
                    ) : null}
                    {row.getVisibleCells().map((cell) => (
                      <td
                        key={cell.id}
                        className={cn(
                          "h-10 border-b border-line-subtle px-3 align-middle",
                          cell.column.columnDef.meta?.sticky && cn("sticky z-[1] bg-inherit", selection ? "left-9" : "left-0"),
                          cell.column.columnDef.meta?.stickyEnd && "lg:sticky lg:right-0 lg:z-[1] lg:border-l lg:bg-inherit",
                          cell.column.columnDef.meta?.className,
                        )}
                      >
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </td>
                    ))}
                  </tr>
                  {expanded ? (
                    <tr>
                      <td colSpan={row.getVisibleCells().length + (selection ? 1 : 0)} className="border-b border-line bg-surface p-0">
                        {/* Stays in view while the wide table scrolls sideways. */}
                        <div className="sticky left-0 w-[100cqw] max-w-full">{expanded}</div>
                      </td>
                    </tr>
                  ) : null}
                  </Fragment>
                );
              })}
        </tbody>
      </table>
      {!isLoading && rows?.length === 0 ? (empty ?? <EmptyState title="Nothing here yet" />) : null}
    </div>
  );
}

interface PaginationProps {
  total: number;
  limit: number;
  offset: number;
  onOffsetChange: (offset: number) => void;
}

export function Pagination({ total, limit, offset, onOffsetChange }: PaginationProps) {
  if (total === 0) return null;
  const end = Math.min(offset + limit, total);
  return (
    <div className="flex h-10 shrink-0 items-center justify-between gap-3 border-t border-line px-4 text-xs text-fg-muted">
      <span className="tabular-nums">
        {formatNumber(offset + 1)}–{formatNumber(end)} of {formatNumber(total)}
      </span>
      <div className="flex items-center gap-1">
        <Button
          variant="ghost"
          size="icon"
          aria-label="Previous page"
          disabled={offset === 0}
          onClick={() => onOffsetChange(Math.max(0, offset - limit))}
        >
          <ChevronLeft />
        </Button>
        <Button variant="ghost" size="icon" aria-label="Next page" disabled={end >= total} onClick={() => onOffsetChange(offset + limit)}>
          <ChevronRight />
        </Button>
      </div>
    </div>
  );
}
