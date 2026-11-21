import type { FunnelRow } from "@/shared/api/generated/model";
import { Button } from "@/shared/ui";
import { NumberTable, type Column } from "../journey/NumberTable";
import { BreakupLines, Chevron, type LineDrill } from "./BreakupLines";
import type { Breakups } from "./useBreakups";

/** What lets a table's rows open in place by channel, then by rep. */
export interface TableBreakup {
  state: Breakups;
  /** The row's id for the request: its campaign (or "all") and its key. */
  parent: (row: FunnelRow) => string;
  /** Under this many, a rate is marked "few". */
  min: number;
  /** Opens the people behind a number on one of the row's lines; nothing where the row has no list of people. */
  drill: (row: FunnelRow) => LineDrill | undefined;
  /** Marks the first row's chevron for the product tour. */
  tour?: string;
}

const name = (row: FunnelRow) =>
  row.detail ? `${row.label} · ${row.detail}` : row.label;

export function FunnelTable({
  rows,
  first,
  columns,
  empty,
  breakup,
}: {
  rows: FunnelRow[];
  first: string;
  columns: Column<FunnelRow>[];
  empty: string;
  breakup?: TableBreakup;
}) {
  const parents = breakup ? rows.map(breakup.parent) : [];
  const anyOpen = parents.some((parent) => breakup?.state.isOpen(parent));
  return (
    <>
      {breakup && rows.length ? (
        <div className="flex flex-wrap justify-end gap-2 px-4 pb-2">
          <Button
            size="sm"
            variant="ghost"
            onClick={() => breakup.state.expandAll(parents)}
          >
            Expand all
          </Button>
          <Button
            size="sm"
            variant="ghost"
            disabled={!anyOpen}
            onClick={() => breakup.state.collapseAll(parents)}
          >
            Collapse all
          </Button>
        </div>
      ) : null}
      <NumberTable
        rows={rows}
        columns={columns}
        rowKey={(r) => r.key}
        first={{ label: first, value: name }}
        emptyText={empty}
        lead={
          breakup &&
          ((row) =>
            row.key === "no_campaign" ? null : (
            <Chevron
              open={breakup.state.isOpen(breakup.parent(row))}
              name={`Open ${name(row)} by channel`}
              onClick={() => breakup.state.toggle(breakup.parent(row))}
              tour={row === rows[0] ? breakup.tour : undefined}
            />
          ))
        }
        after={
          breakup &&
          ((row) =>
            row.key !== "no_campaign" && breakup.state.isOpen(breakup.parent(row)) ? (
              <BreakupLines
                parent={breakup.parent(row)}
                state={breakup.state}
                min={breakup.min}
                span={columns.length}
                drill={breakup.drill(row)}
              />
            ) : null)
        }
      />
    </>
  );
}
