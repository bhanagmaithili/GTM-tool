import { useState, type ReactNode } from "react";

import type { PlanChannelRow } from "@/shared/api/generated/model";
import { Link } from "react-router-dom";

import { formatDay } from "@/shared/lib/format";
import { ChainText } from "./ChainText";
import { PagesToggle } from "./PagesTable";
import { Chips, CountsText, Rows, StatePill, WorksIn, type Col } from "./parts";
import { StandardStrip } from "./StandardStrip";
import { TargetEditor } from "./TargetEditor";

type Group = "all" | "running" | "planned" | "parked";

export const filterOptions = (rows: PlanChannelRow[]) => [
  { value: "all" as Group, label: `All (${rows.length})` },
  { value: "running" as Group, label: `Running (${rows.filter((r) => r.group === "running").length})` },
  { value: "planned" as Group, label: `Planned (${rows.filter((r) => r.group === "planned").length})` },
  { value: "parked" as Group, label: `Parked or blocked (${rows.filter((r) => r.group === "parked").length})` },
];

const Owner = ({ r }: { r: PlanChannelRow }) => <span>{r.owner?.name ?? (r.owner_role_label ? <span>Unassigned <span className="text-fg-muted">({r.owner_role_label})</span></span> : null) ?? r.owner_note ?? <span className="text-fg-subtle">Unassigned</span>}{r.owner && r.owner_note ? <span className="block text-xs text-fg-muted">{r.owner_note}</span> : null}</span>;
/** A channel that points at another motion shows that motion's own numbers: upcoming events, the next one and the checklist so far. */
function Pointer({ r }: { r: PlanChannelRow }) {
  const p = r.pointer;
  if (!p) return null;
  return (
    <span className="mt-0.5 block text-xs font-normal text-fg-muted">
      {p.events} upcoming {p.events === 1 ? "event" : "events"}{p.next_event ? `, next ${p.next_event.name}${p.next_event.starts ? ` (${formatDay(p.next_event.starts)})` : ""}` : ""}; checklist {p.checklist_done} of {p.checklist_total} done.{" "}
      <Link to={`/marketing/control/${p.motion_key}`} className="font-medium text-accent hover:underline">See {p.motion_name} tab</Link>
    </span>
  );
}
const TargetCell = ({ r }: { r: PlanChannelRow }) => (
  <span className="flex flex-col"><TargetEditor channelId={r.id} label={r.target_label} count={r.target_count} per={r.target_per} canEdit />{r.rhythm ? <span className="text-xs text-fg-subtle">{r.rhythm}</span> : null}</span>
);
const Approver = ({ r }: { r: PlanChannelRow }) => (r.approval_chains?.length ? <ChainText chains={r.approval_chains} /> : <span>{r.approver?.name ?? r.approver_note ?? <span className="text-fg-subtle">None</span>}</span>);
const Result = ({ r }: { r: PlanChannelRow }) => (r.result_so_far ? <span title={[r.result_source, r.result_as_of].filter(Boolean).join(", as of ")}>{r.result_so_far}</span> : <span className="text-fg-subtle">—</span>);

export function ChannelFilter({ rows, value, onChange }: { rows: PlanChannelRow[]; value: Group; onChange: (v: Group) => void }) {
  return <Chips label="Filter channels by state" options={filterOptions(rows)} value={value} onChange={onChange} />;
}

export function useGroup() {
  return useState<Group>("all");
}

// Whole class names, so Tailwind sees them: one more column when the Standard is shown.
const GRIDS = {
  motion: "md:grid-cols-[repeat(11,minmax(0,1fr))]", motionWith: "md:grid-cols-[repeat(12,minmax(0,1fr))]",
  edit: "md:grid-cols-[minmax(0,1.3fr)_repeat(9,minmax(0,1fr))_minmax(0,1.6fr)]", editWith: "md:grid-cols-[minmax(0,1.3fr)_repeat(10,minmax(0,1fr))_minmax(0,1.6fr)]",
  plain: "md:grid-cols-[minmax(0,1.3fr)_repeat(9,minmax(0,1fr))]", plainWith: "md:grid-cols-[minmax(0,1.3fr)_repeat(10,minmax(0,1fr))]",
};

/** Every channel of a motion, one row each, including the ones not started or parked. */
export function ChannelsTable({ rows, group, period, showMotion, actions }: { rows: PlanChannelRow[]; group: Group; period: string; showMotion?: boolean; actions?: (r: PlanChannelRow) => ReactNode }) {
  const shown = group === "all" ? rows : rows.filter((r) => r.group === group);
  const withStandard = shown.some((r) => r.standard);  // the column appears only when the server sent the Standard
  const cols: Col<PlanChannelRow>[] = [
    ...(showMotion ? [{ head: "Motion", cell: (r: PlanChannelRow) => <Link to={`/marketing/control/${r.motion_key}`} className="hover:underline">{r.motion_name}</Link> }] : []),
    { head: "Channel", cell: (r) => <span className="font-medium text-fg">{r.name}<Pointer r={r} />{/framer/i.test(r.tool ?? "") ? <PagesToggle channelId={r.id} /> : null}</span> },
    { head: "Owner", cell: (r) => <Owner r={r} /> },
    { head: "Target output", cell: (r) => <TargetCell r={r} /> },
    { head: "Owner works it in", cell: (r) => <WorksIn channel={r} /> },
    { head: "Approver", hint: "Shows the approval chain where the channel has a content sequence; otherwise the channel's approver.", cell: (r) => <Approver r={r} /> },
    { head: "Tool", cell: (r) => r.tool ?? "—" },
    { head: "Measured by", cell: (r) => r.measured_by ?? "—" },
    { head: "Result so far", cell: (r) => <Result r={r} /> },
    { head: period, cell: (r) => <CountsText counts={r.counts} /> },
    { head: "Audit findings", cell: (r) => (r.open_findings ? <span className={r.high_findings ? "font-medium text-red-600" : undefined}>{r.open_findings} open{r.high_findings ? `, ${r.high_findings} high` : ""}</span> : <span className="text-fg-subtle">None</span>) },
    ...(withStandard ? [{ head: "Standard", cell: (r: PlanChannelRow) => (r.standard ? <StandardStrip standard={r.standard} gates={r.gates} /> : <span className="text-fg-subtle">—</span>) }] : []),
    { head: "State", cell: (r) => <StatePill channel={r} /> },
    ...(actions ? [{ head: "Edit plan", cell: actions }] : []),
  ];
  const grid = showMotion ? (withStandard ? GRIDS.motionWith : GRIDS.motion) : actions ? (withStandard ? GRIDS.editWith : GRIDS.edit) : (withStandard ? GRIDS.plainWith : GRIDS.plain);
  return <Rows cols={cols} rows={shown} keyOf={(r) => r.id} empty="No channels here." grid={grid} />;
}

export { Owner as OwnerCell, Result as ResultCell };
