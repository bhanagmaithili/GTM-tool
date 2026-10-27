import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
  type RowData,
  type SortingState,
} from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight } from "lucide-react";
import type { MouseEvent, ReactNode } from "react";

import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Button } from "./button";
import { EmptyState, ErrorState, Skeleton } from "./feedback";

declare module "@tanstack/react-table" {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  interface ColumnMeta<TData extends RowData, TValue> {
    /** Classes for this column's header and cells: width, alignment. */
    className?: string;
    /** Keep this column in view while the table scrolls sideways (the record's name). */
    sticky?: boolean;
  }
}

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
  skeletonRows?: number;
  className?: string;
}

function Checkbox({ checked, indeterminate, label, onChange }: { checked: boolean; indeterminate?: boolean; label: string; onChange: (checked: boolean) => void }) {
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
    <div className={cn("min-h-0 overflow-auto", className)}>
      <table className="w-full border-separate border-spacing-0 text-sm">
        <thead className="sticky top-0 z-10">
          {table.getHeaderGroups().map((group) => (
            <tr key={group.id}>
              {selection ? (
                <th scope="col" className="sticky left-0 z-20 w-9 border-b border-line bg-surface py-0 pr-1 pl-4 text-left">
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
                      "h-8 border-b border-line bg-surface px-3 text-left text-xs font-medium whitespace-nowrap text-fg-muted",
                      header.column.columnDef.meta?.sticky && cn("sticky z-20", selection ? "left-9" : "left-0"),
                      header.column.columnDef.meta?.className,
                    )}
                  >
                    {header.column.getCanSort() ? (
                      <button
                        type="button"
                        onClick={header.column.getToggleSortingHandler()}
                        className="-mx-1 inline-flex items-center gap-1 rounded px-1 py-0.5 hover:bg-surface-overlay hover:text-fg"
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
        <tbody>
          {isLoading
            ? Array.from({ length: skeletonRows }, (_, index) => (
                <tr key={index}>
                  {selection ? <td className="h-10 border-b border-line-subtle pl-4" /> : null}
                  {columns.map((_, cell) => (
                    <td key={cell} className="h-10 border-b border-line-subtle px-3">
                      <Skeleton className="h-3.5 w-3/4" />
                    </td>
                  ))}
                </tr>
              ))
            : table.getRowModel().rows.map((row) => {
                const isSelected = selection?.selected.has(row.id) ?? false;
                return (
                  <tr
                    key={row.id}
                    aria-selected={selection ? isSelected : undefined}
                    onClick={onRowClick ? handleRowClick(row.original) : undefined}
                    className={cn(
                      "group/row bg-surface",
                      isSelected ? "bg-selected" : onRowClick && "hover:bg-surface-raised",
                      onRowClick && "cursor-pointer",
                    )}
                  >
                    {selection ? (
                      <td className="sticky left-0 z-[1] h-10 border-b border-line-subtle bg-inherit pr-1 pl-4">
                        <Checkbox label="Select row" checked={isSelected} onChange={(on) => toggleOne(row.id, on)} />
                      </td>
                    ) : null}
                    {row.getVisibleCells().map((cell) => (
                      <td
                        key={cell.id}
                        className={cn(
                          "h-10 border-b border-line-subtle px-3 align-middle",
                          cell.column.columnDef.meta?.sticky && cn("sticky z-[1] bg-inherit", selection ? "left-9" : "left-0"),
                          cell.column.columnDef.meta?.className,
                        )}
                      >
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </td>
                    ))}
                  </tr>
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
