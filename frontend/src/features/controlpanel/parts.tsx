import type { ReactNode } from "react";

import type { PlanChannelRow, PlanCounts, PlanItemRow } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatDay } from "@/shared/lib/format";
import { Tag, type TagColor } from "@/shared/ui";

const VERDICT_COLOR: Record<string, TagColor> = { working: "green", too_early: "amber", not_working: "red" };
export const VERDICT_DOT: Record<string, string> = { working: "bg-green-500", too_early: "bg-amber-500", not_working: "bg-red-500" };
export const STATE_COLOR: Record<string, TagColor> = {
  on_track: "green", at_risk: "amber", stalled: "red", waiting_approval: "amber", experiment: "blue", planned: "gray", not_started: "gray", blocked: "red", parked: "gray", built_off: "gray", needs_build: "red", see_events: "blue",
};
const WORKS_COLOR: Record<string, TagColor> = { exists: "green", partly: "amber", needs_build: "red" };

export function VerdictPill({ verdict, label }: { verdict?: string | null; label?: string | null }) {
  return verdict ? <Tag color={VERDICT_COLOR[verdict] ?? "gray"} dot>{label ?? verdict}</Tag> : <Tag color="gray">Not reviewed yet</Tag>;
}

export function StatePill({ channel }: { channel: PlanChannelRow }) {
  return (
    <span className="inline-flex flex-col items-start gap-0.5">
      <Tag color={STATE_COLOR[channel.state] ?? "gray"}>{channel.state_label}</Tag>
      {channel.state_reason ? <span className="text-xs text-fg-muted">{channel.state_reason}</span> : null}
    </span>
  );
}

export function WorksIn({ channel }: { channel: PlanChannelRow }) {
  if (!channel.works_in_label) return <span className="text-fg-subtle">—</span>;
  return (
    <span className="inline-flex flex-col items-start gap-0.5">
      <span>{channel.works_in_label}</span>
      {channel.works_in_status_label ? <Tag color={WORKS_COLOR[channel.works_in_status ?? ""] ?? "gray"}>{channel.works_in_status_label}</Tag> : null}
    </span>
  );
}

/** A thin bar of coloured parts (each a share of 1 and a fill class), drawn as SVG so it needs no inline style. */
export function Bar({ parts, className }: { parts: [number, string][]; className?: string }) {
  let x = 0;
  return (
    <svg aria-hidden viewBox="0 0 100 4" preserveAspectRatio="none" className={cn("h-1.5 w-24 shrink-0 overflow-hidden rounded-full", className)}>
      <rect width="100" height="4" className="fill-surface-overlay" />
      {parts.map(([share, fill]) => {
        const w = Math.max(0, Math.min(1, share)) * 100;
        const rect = <rect key={fill} x={x} width={w} height="4" className={fill} />;
        x += w;
        return rect;
      })}
    </svg>
  );
}

/** "3 done, 2 due, 1 overdue": overdue in red; nothing in the period reads as a dash. */
export function CountsText({ counts }: { counts: PlanCounts }) {
  const done = counts.done ?? 0, due = counts.due ?? 0, overdue = counts.overdue ?? 0;
  const total = done + due + overdue;
  if (total === 0) return <span className="text-fg-subtle">—</span>;
  return (
    <span className="inline-flex min-w-0 flex-col gap-1 tabular-nums">
      <Bar parts={[[done / total, "fill-green-500"], [due / total, "fill-blue-500"], [overdue / total, "fill-red-500"]]} />
      <span className="text-xs text-fg-muted">
        {done} done, {due} due{overdue ? <>, <span className="font-medium text-red-600">{overdue} overdue</span></> : ", 0 overdue"}
      </span>
    </span>
  );
}

export function ItemStatus({ item }: { item: PlanItemRow }) {
  const color: TagColor = ({ done: "green", ready_to_post: "green", needs_approval: "amber", in_review: "blue", blocked: "red" } as Record<string, TagColor>)[item.status] ?? "gray";
  return (
    <span className="flex flex-wrap items-center gap-1">
      {item.overdue ? <Tag color="red">Overdue</Tag> : null}
      {item.overdue && item.status === "todo" ? null : <Tag color={color}>{item.status_label}</Tag>}
      {item.conversion ? <Tag color="blue">Conversion</Tag> : null}
      {item.item_type === "campaign" ? <Tag color="gray">Campaign</Tag> : item.item_type === "content" ? <Tag color="gray">Content</Tag> : item.item_type === "event_checklist" ? <Tag color="gray">Event checklist item</Tag> : null}
      {item.channel_parked ? <Tag color="amber">Channel parked: cancel or keep</Tag> : null}
    </span>
  );
}

export function DueDate({ value, late }: { value?: string | null; late?: boolean }) {
  if (!value) return <span className="text-fg-subtle">No date</span>;
  return late ? <Tag color="red">{formatDay(value)}</Tag> : <span className="tabular-nums">{formatDay(value)}</span>;
}

export function Chips<T extends string>({ label, options, value, onChange }: { label: string; options: { value: T; label: string }[]; value: T; onChange: (v: T) => void }) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-1.5">
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={o.value === value} onClick={() => onChange(o.value)}
          className={cn("min-h-8 rounded-full border px-3 text-xs", o.value === value ? "border-accent bg-accent/10 font-medium text-fg" : "border-line text-fg-muted hover:bg-surface-overlay")}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export interface Col<R> { head: string; cell: (row: R) => ReactNode; hint?: string }  // hint: one help line under the header row

/**
 * Rows that are a table from 768 px up and stacked cards below it: every cell keeps its heading, nothing is cut off and the page never
 * scrolls sideways at 390 px. ``cols`` gives the grid's column widths.
 */
export function Rows<R>({ cols, rows, keyOf, empty, grid }: { cols: Col<R>[]; rows: R[]; keyOf: (row: R) => string; empty: string; grid: string }) {
  if (rows.length === 0) return <p className="py-2 text-sm text-fg-muted">{empty}</p>;
  return (
    <div role="table" className="flex flex-col text-sm">
      <div role="row" className={cn("hidden gap-3 border-b border-line px-1 pb-1.5 text-xs font-medium text-fg-muted md:grid", grid)}>
        {cols.map((c) => <div key={c.head} role="columnheader">{c.head}</div>)}
      </div>
      {cols.filter((c) => c.hint).map((c) => <p key={c.head} className="px-1 pt-1 text-xs text-fg-muted">{c.hint}</p>)}
      {rows.map((row) => (
        <div key={keyOf(row)} role="row" className={cn("grid gap-x-3 gap-y-1 border-b border-line-subtle px-1 py-2.5 last:border-0", grid)}>
          {cols.map((c) => (
            <div key={c.head} role="cell" className="min-w-0 break-words">
              <span className="mr-2 text-xs text-fg-muted md:hidden">{c.head}</span>
              {c.cell(row)}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
