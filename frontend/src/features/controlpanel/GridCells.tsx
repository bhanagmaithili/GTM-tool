import type { ReactNode } from "react";

import type { PlanChannelRow, PlanLive, PlanLiveSource } from "@/shared/api/generated/model";
import { formatDay } from "@/shared/lib/format";
import { Tag } from "@/shared/ui";
import { STATE_COLOR } from "./parts";

const lv = (r: PlanChannelRow): PlanLive => r.live ?? {};
/** One short line, with the reasons behind it one click away (a row of the grid never grows into a paragraph). */
function Why({ short, long }: { short: string; long: string }) {
  return (
    <details className="text-xs text-fg-muted">
      <summary className="cursor-pointer">{short}</summary>
      <span className="mt-1 block">{long}</span>
    </details>
  );
}
const Muted = ({ children }: { children: ReactNode }) => <span className="block text-xs text-fg-muted">{children}</span>;

/** The live column first (read from the records), the stored plan text as the fallback, and what is missing when neither has anything. */
function Sourced({ live, stored, none }: { live?: PlanLiveSource; stored?: string | null; none: string }) {
  if (live?.text) {
    return (
      <span>
        {live.text}
        {live.as_of ? <Muted>as of {formatDay(live.as_of)}</Muted> : null}
        {stored && stored !== live.text ? <Muted>Plan says: {stored}</Muted> : null}
      </span>
    );
  }
  return (
    <span>
      {stored ?? <span className="text-fg-subtle">—</span>}
      {live?.missing ? <Why short={none} long={live.missing} /> : null}
    </span>
  );
}

export const ToolCell = ({ r }: { r: PlanChannelRow }) => <Sourced live={lv(r).tool} stored={r.tool} none="Not wired to a tool yet." />;
export const MeasuredCell = ({ r }: { r: PlanChannelRow }) => <Sourced live={lv(r).measured_by} stored={r.measured_by} none="Not wired to a source yet." />;

export function ResultCell({ r }: { r: PlanChannelRow }) {
  const live: PlanLiveSource = lv(r).result ?? {};
  if (live.text) {
    return (
      <span title={live.source ?? undefined}>
        {live.text}
        {live.as_of ? <Muted>{live.source}, period ending {formatDay(live.as_of)}{live.synced_at ? `, synced ${formatDay(live.synced_at)}` : ""}</Muted> : live.source ? <Muted>{live.source}</Muted> : null}
      </span>
    );
  }
  if (r.result_so_far) return <span title={[r.result_source, r.result_as_of].filter(Boolean).join(", as of ")}>{r.result_so_far}</span>;
  return <span>{live.missing ? <Why short="No number yet. Enter one in Edit tiles and numbers." long={live.missing} /> : <span className="text-fg-subtle">—</span>}</span>;
}

export function OwnerCell({ r }: { r: PlanChannelRow }) {
  const live = lv(r).owner;
  if (live) {
    return (
      <span>
        {live.name}
        {lv(r).owner_source ? <Muted>{lv(r).owner_source}</Muted> : null}
        {lv(r).owner_records ? <Muted>Records: {lv(r).owner_records}</Muted> : null}
      </span>
    );
  }
  return (
    <span>
      {r.owner?.name ?? (r.owner_role_label ? <span>Unassigned <span className="text-fg-muted">({r.owner_role_label})</span></span> : null) ?? r.owner_note ?? <span className="text-fg-subtle">Unassigned</span>}
      {r.owner && r.owner_note ? <Muted>{r.owner_note}</Muted> : null}
    </span>
  );
}

export function StateCell({ r }: { r: PlanChannelRow }) {
  const live = lv(r);
  const state = live.state ?? r.state;
  return (
    <span className="inline-flex flex-col items-start gap-0.5">
      <Tag color={STATE_COLOR[state] ?? "gray"}>{live.state_label ?? r.state_label}</Tag>
      {(live.state_reason ?? r.state_reason) ? <span className="text-xs text-fg-muted">{live.state_reason ?? r.state_reason}</span> : null}
      {live.state_recorded_label ? <span className="text-xs text-fg-subtle">Plan says: {live.state_recorded_label}</span> : null}
      {live.facts_state_label ? <span className="text-xs text-amber-700">Facts show: {live.facts_state_label}</span> : null}
    </span>
  );
}

export function WorksInCell({ r }: { r: PlanChannelRow }) {
  if (!r.works_in_label) return <span className="text-fg-subtle">—</span>;
  const status = lv(r).works_in_status ?? r.works_in_status;
  const label = lv(r).works_in_status_label ?? r.works_in_status_label;
  return (
    <span className="inline-flex flex-col items-start gap-0.5">
      <span>{r.works_in_label}</span>
      {label ? <Tag color={status === "exists" ? "green" : status === "partly" ? "amber" : "red"}>{label}</Tag> : null}
      {lv(r).works_in_why ? <Muted>{lv(r).works_in_why}</Muted> : null}
    </span>
  );
}

/** Tasks that sit under no channel (blank, or a topic label): they are in no row above, so say how many. */
export function NoChannelNote({ count }: { count?: number }) {
  if (!count) return null;
  return <p className="text-xs text-fg-muted">{count} open {count === 1 ? "task sits" : "tasks sit"} under no channel (blank or a topic label such as Weekly rhythm), so {count === 1 ? "it is" : "they are"} not counted in any row above.</p>;
}

/** Channels that still carry rhythm words typed earlier but have no target: the words are shown as written, and this says how many need a target. */
export function RhythmNote({ rows }: { rows: PlanChannelRow[] }) {
  const n = rows.filter((r) => r.rhythm && !r.target_label).length;
  if (!n) return null;
  return <p className="text-xs text-fg-muted">{n} {n === 1 ? "channel has" : "channels have"} rhythm words but no target yet (shown as "Plan says"). Set a target in Edit channel so the schedule can follow it.</p>;
}
