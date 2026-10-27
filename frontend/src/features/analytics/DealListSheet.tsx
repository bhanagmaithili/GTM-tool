import { Download } from "lucide-react";
import { Link } from "react-router-dom";

import { datedFilename, downloadCsv, toCsv } from "@/shared/lib/csv";
import { formatDay, formatNumber } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { Button, Dialog, EmptyState, ErrorState, Skeleton, Tag } from "@/shared/ui";
import type { DealRow } from "./dealRows";

export type DealColumn = "amount" | "stage" | "daysInStage" | "closeDate" | "reachedOn" | "meetingDate" | "meetingWith" | "move" | "note" | "category" | "geography" | "source";

const LABELS: Record<DealColumn, string> = {
  amount: "Amount",
  stage: "Stage",
  daysInStage: "Days in stage",
  closeDate: "Close date",
  reachedOn: "Reached on",
  meetingDate: "Date of meeting",
  meetingWith: "Meeting booked with",
  move: "Stage move",
  note: "Note",
  category: "Forecast",
  geography: "Geography",
  source: "Source",
};

function cell(row: DealRow, column: DealColumn): string {
  switch (column) {
    case "amount":
      return row.amount !== null && row.amount !== undefined ? money(row.amount, row.currency) : "";
    case "daysInStage":
      return row.daysInStage !== null && row.daysInStage !== undefined ? `${row.daysInStage}d` : "";
    case "closeDate":
      return row.closeDate ? formatDay(row.closeDate) : "";
    case "reachedOn":
      return row.reachedOn ? formatDay(row.reachedOn.slice(0, 10)) : "";
    case "meetingDate":
      return row.meetingDate ? formatDay(row.meetingDate) : "";
    default:
      return row[column] ?? "";
  }
}

function csv(rows: DealRow[], columns: DealColumn[], labels: Record<DealColumn, string>) {
  return toCsv([
    ["Deal", "Account", "AE", "SDR", ...columns.map((c) => labels[c]), "Events"],
    ...rows.map((r) => [r.name, r.account, r.ae, r.sdr, ...columns.map((c) => (c === "amount" ? r.amount : cell(r, c))), (r.events ?? []).join("; ")]),
  ]);
}

interface Props {
  title: string;
  /** Who and when the list covers, e.g. "Dyuthith Din · last 30 days". */
  subtitle?: string;
  rows: DealRow[] | undefined;
  loading?: boolean;
  error?: unknown;
  columns: DealColumn[];
  /** What the "note" column holds here, e.g. "Why it's flagged". */
  noteLabel?: string;
  onClose: () => void;
}

/** The deals behind a number: open any of them, or take the list away as CSV. */
export function DealListSheet({ title, subtitle, rows, loading, error, columns, noteLabel, onClose }: Props) {
  const labels = noteLabel ? { ...LABELS, note: noteLabel } : LABELS;
  const total = (rows ?? []).reduce((sum, row) => sum + (row.amount ?? 0), 0);
  const count = rows?.length ?? 0;
  const description = loading
    ? "Loading…"
    : `${formatNumber(count)} deal${count === 1 ? "" : "s"}${columns.includes("amount") && total ? ` · ${money(total)}` : ""}${subtitle ? ` · ${subtitle}` : ""}`;
  return (
    <Dialog
      open
      side="right"
      className="w-[min(46rem,100vw)]"
      onOpenChange={(open) => !open && onClose()}
      title={title}
      description={description}
      footer={
        <Button disabled={!count} onClick={() => rows && downloadCsv(datedFilename(title.toLowerCase().replace(/[^a-z0-9]+/g, "-")), csv(rows, columns, labels))}>
          <Download /> Export CSV
        </Button>
      }
    >
      {loading ? (
        <Skeleton className="h-48" />
      ) : error ? (
        <ErrorState title="Couldn't load these deals" />
      ) : !count ? (
        <EmptyState title="No deals here" description="Nothing behind this number for the current filters." />
      ) : (
        <ul className="divide-y divide-line-subtle">
          {(rows ?? []).map((row, index) => (
            <li key={`${row.id}-${index}`} className="py-2.5 text-sm">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <Link to={`/deals/${row.id}`} className="font-medium text-fg hover:underline">
                    {row.name}
                  </Link>
                  <p className="text-xs text-fg-muted">
                    {[row.account && row.account !== row.name ? row.account : "", row.ae ? `AE ${row.ae}` : "", row.sdr ? `SDR ${row.sdr}` : ""].filter(Boolean).join(" · ") ||
                      "Unassigned"}
                  </p>
                </div>
                {columns.includes("amount") && row.amount ? <span className="shrink-0 font-medium text-fg tabular-nums">{money(row.amount, row.currency)}</span> : null}
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-muted">
                {columns
                  .filter((column) => column !== "amount" && cell(row, column))
                  .map((column) => (
                    <span key={column}>
                      <span className="text-fg-subtle">{labels[column]}</span> {cell(row, column)}
                    </span>
                  ))}
                {row.mql ? <Tag color="green">MQL</Tag> : null}
                {(row.events ?? []).slice(0, 2).map((event) => (
                  <Tag key={event} color="purple">
                    {event}
                  </Tag>
                ))}
                {(row.events?.length ?? 0) > 2 ? <span title={row.events?.join(", ")}>+{(row.events?.length ?? 0) - 2}</span> : null}
              </div>
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  );
}
