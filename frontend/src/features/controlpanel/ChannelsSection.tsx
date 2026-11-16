import { useState, type ReactNode } from "react";

import type { PlanChannelRow } from "@/shared/api/generated/model";
import { Link } from "react-router-dom";

import { Chips, CountsText, Rows, StatePill, WorksIn, type Col } from "./parts";

type Group = "all" | "running" | "planned" | "parked";

export const filterOptions = (rows: PlanChannelRow[]) => [
  { value: "all" as Group, label: `All (${rows.length})` },
  { value: "running" as Group, label: `Running (${rows.filter((r) => r.group === "running").length})` },
  { value: "planned" as Group, label: `Planned (${rows.filter((r) => r.group === "planned").length})` },
  { value: "parked" as Group, label: `Parked or blocked (${rows.filter((r) => r.group === "parked").length})` },
];

const Owner = ({ r }: { r: PlanChannelRow }) => <span>{r.owner?.name ?? (r.owner_role_label ? <span>Unassigned <span className="text-fg-muted">({r.owner_role_label})</span></span> : null) ?? r.owner_note ?? <span className="text-fg-subtle">Unassigned</span>}{r.owner && r.owner_note ? <span className="block text-xs text-fg-muted">{r.owner_note}</span> : null}</span>;
const Approver = ({ r }: { r: PlanChannelRow }) => <span>{r.approver?.name ?? r.approver_note ?? <span className="text-fg-subtle">None</span>}</span>;
const Result = ({ r }: { r: PlanChannelRow }) => (r.result_so_far ? <span title={[r.result_source, r.result_as_of].filter(Boolean).join(", as of ")}>{r.result_so_far}</span> : <span className="text-fg-subtle">—</span>);

export function ChannelFilter({ rows, value, onChange }: { rows: PlanChannelRow[]; value: Group; onChange: (v: Group) => void }) {
  return <Chips label="Filter channels by state" options={filterOptions(rows)} value={value} onChange={onChange} />;
}

export function useGroup() {
  return useState<Group>("all");
}

/** Every channel of a motion, one row each, including the ones not started or parked. */
export function ChannelsTable({ rows, group, period, showMotion, actions }: { rows: PlanChannelRow[]; group: Group; period: string; showMotion?: boolean; actions?: (r: PlanChannelRow) => ReactNode }) {
  const shown = group === "all" ? rows : rows.filter((r) => r.group === group);
  const cols: Col<PlanChannelRow>[] = [
    ...(showMotion ? [{ head: "Motion", cell: (r: PlanChannelRow) => <Link to={`/marketing/control/${r.motion_key}`} className="hover:underline">{r.motion_name}</Link> }] : []),
    { head: "Channel", cell: (r) => <span className="font-medium text-fg">{r.name}</span> },
    { head: "Owner", cell: (r) => <Owner r={r} /> },
    { head: "Rhythm", cell: (r) => r.rhythm ?? "—" },
    { head: "Owner works it in", cell: (r) => <WorksIn channel={r} /> },
    { head: "Approver", cell: (r) => <Approver r={r} /> },
    { head: "Tool", cell: (r) => r.tool ?? "—" },
    { head: "Measured by", cell: (r) => r.measured_by ?? "—" },
    { head: "Result so far", cell: (r) => <Result r={r} /> },
    { head: period, cell: (r) => <CountsText counts={r.counts} /> },
    { head: "State", cell: (r) => <StatePill channel={r} /> },
    ...(actions ? [{ head: "Edit plan", cell: actions }] : []),
  ];
  return <Rows cols={cols} rows={shown} keyOf={(r) => r.id} empty="No channels here." grid={showMotion ? "md:grid-cols-[repeat(11,minmax(0,1fr))]" : (actions ? "md:grid-cols-[minmax(0,1.3fr)_repeat(9,minmax(0,1fr))_minmax(0,1.6fr)]" : "md:grid-cols-[minmax(0,1.3fr)_repeat(9,minmax(0,1fr))]")} />;
}

export { Owner as OwnerCell, Result as ResultCell };
