import { useState } from "react";

import { useControlAddChannel, useControlChangeChannel, useControlSetChannelState, useControlSetChannelTarget } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { PlanChannelRow, PlanChoice } from "@/shared/api/generated/model";
import { Link } from "react-router-dom";

import { Button, Dialog, Field, Input, toast } from "@/shared/ui";
import { ChainText } from "./ChainText";
import { Choice, PersonChoice, ROLE_OPTIONS, problem, useRefreshPlan } from "./forms";

type Common = { motionKey: string; states: PlanChoice[]; worksIn: PlanChoice[]; onClose: () => void };
const STOPPED = ["parked", "blocked"];
const POINTS = [{ value: "events", label: "Events" }, { value: "be-found", label: "A. Be found" }, { value: "be-there", label: "B. Be there" }, { value: "abm", label: "C. ABM hunt list" }, { value: "advocacy", label: "D. Advocacy and upsells" }];

const PER = [{ value: "week", label: "per week" }, { value: "fortnight", label: "per fortnight" }, { value: "month", label: "per month" }, { value: "quarter", label: "per quarter" }, { value: "year", label: "per year" }, { value: "once", label: "once (no repeat)" }];
const OTHER = "__other__";

/** A choice from a list, with "Something else" only when the list does not have it: the stored value is always shown, never lost. */
function ListChoice({ label, value, options, onChange }: { label: string; value: string; options: PlanChoice[]; onChange: (v: string) => void }) {
  const known = options.some((o) => o.value === value);
  const [other, setOther] = useState(Boolean(value) && !known);
  return (
    <span className="flex flex-col gap-1.5">
      <Choice label={label} value={other ? OTHER : value} none="Not set" options={[...options.map((o) => ({ value: o.value, label: o.label })), { value: OTHER, label: "Something else (type it)" }]} onChange={(v) => { if (v === OTHER) { setOther(true); onChange(""); } else { setOther(false); onChange(v); } }} />
      {other ? <Input aria-label={`${label}, typed`} value={value} onChange={(e) => onChange(e.target.value)} /> : null}
    </span>
  );
}

/** The one line under the form that says what the change does, in words. */
export function effectLine(count: string, per: string, channel?: PlanChannelRow): string {
  const sequences = channel?.live?.sequences ?? [];
  if (!per) return sequences.length ? "No target: each content sequence runs on its own Repeats." : "No target is set, so nothing is scheduled from this channel.";
  const words = per === "once" ? "once" : `${Number(count) || 1} ${Number(count) === 1 || !count ? "piece" : "pieces"} ${PER.find((o) => o.value === per)?.label ?? per}`;
  if (!sequences.length) return `This channel has no content sequence yet. The target (${words}) is kept and a sequence will follow it once there is one.`;
  return per === "once" ? "Each content sequence of this channel will make one run, once, from its next run." : `The ${sequences.length === 1 ? "sequence" : "sequences"} on this channel will draft ${words} from ${sequences.length === 1 ? "its" : "their"} next run.`;
}

/** Add a channel to the motion, or edit one: ONE form for who owns it, who approves it, how often, where it runs and how it is measured. The state has its own Park or restart dialog, so a park always carries its reason. */
export function ChannelDialog({ channel, motionKey, states, worksIn, tools, measured, onClose }: Common & { channel?: PlanChannelRow; tools: PlanChoice[]; measured: PlanChoice[] }) {
  const [f, setF] = useState({
    name: channel?.name ?? "", owner: channel?.owner?.id ?? "", owner_note: channel?.owner_note ?? "", owner_role: channel?.owner_role ?? "", points: channel?.points_to_motion ?? "", approver_role: channel?.approver_role ?? "", works_in: channel?.works_in ?? "",
    approver: channel?.approver?.id ?? "", approver_note: channel?.approver_note ?? "", tool: channel?.tool ?? "", measured_by: channel?.measured_by ?? "",
    count: channel?.target_count ? String(channel.target_count) : "1", per: channel?.target_per ?? "",
    state: channel?.state ?? "planned", reason: channel?.state_reason ?? "",
  });
  const [error, setError] = useState<string | null>(null);
  const refresh = useRefreshPlan();
  const add = useControlAddChannel();
  const change = useControlChangeChannel();
  const target = useControlSetChannelTarget();
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v });
  const chain = channel?.approval_chains ?? [];
  const body = {
    owner_user_id: f.owner || null, owner_note: f.owner_note || null, points_to_motion: f.points || null, owner_role: f.owner ? null : f.owner_role || null, works_in: f.works_in || null,
    ...(chain.length ? {} : { approver_user_id: f.approver || null, approver_role: f.approver ? null : f.approver_role || null }), approver_note: f.approver_note || null, tool: f.tool || null, measured_by: f.measured_by || null,
  };
  const targetBody = f.per ? { count: f.per === "once" ? null : Math.round(Number(f.count)), per: f.per } : { count: null, per: null };
  const targetChanged = !channel || (channel.target_per ?? "") !== f.per || (f.per !== "once" && (channel.target_count ?? 1) !== Math.round(Number(f.count)));
  const fail = (e: unknown) => setError(problem(e, "It didn't save. Try again."));
  const finish = () => { toast.success(channel ? "Channel saved" : "Channel added"); void refresh(); onClose(); };
  const save = () => {
    if (!channel && !f.name.trim()) { setError("A channel needs a name."); return; }
    if (f.per && f.per !== "once" && !(Number(f.count) >= 1)) { setError("Say how many: a number of one or more."); return; }
    if (channel) {
      change.mutate({ channelId: channel.id, data: body }, { onSuccess: () => { if (targetChanged) target.mutate({ channelId: channel.id, data: targetBody }, { onSuccess: finish, onError: fail }); else finish(); }, onError: fail });
    } else {
      add.mutate({ key: motionKey, data: { ...body, name: f.name, state: f.state, state_reason: f.reason || null } }, { onSuccess: (created) => { const id = (created as { id?: string } | undefined)?.id; if (id && f.per) target.mutate({ channelId: id, data: targetBody }, { onSuccess: finish, onError: fail }); else finish(); }, onError: fail });
    }
  };
  const busy = add.isPending || change.isPending || target.isPending;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={channel ? `Edit ${channel.name}` : "Add channel"} description="Owners see their action items on their own pages. Nothing is sent from here."
      footer={<>{error ? <p role="alert" className="w-full text-sm text-danger">{error}</p> : null}<Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} onClick={save}>Save channel</Button></>}>
      <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
        {channel ? <Field label="Channel" hint="The name comes from the plan and is the same on every screen."><span className="text-sm font-medium">{channel.name}</span></Field>
          : <Field label="Channel"><Input value={f.name} onChange={(e) => set("name")(e.target.value)} /></Field>}
        <Field label="Owner"><PersonChoice label="Owner" value={f.owner} onChange={set("owner")} none="Not a user (note below)" /></Field>
        {f.owner ? null : <Field label="Owner role"><Choice label="Owner role" value={f.owner_role} none="No role" options={ROLE_OPTIONS} onChange={set("owner_role")} /></Field>}
        <Field label="Owner note" hint="For an owner who is not a user, such as Demo team or To assign."><Input value={f.owner_note} onChange={(e) => set("owner_note")(e.target.value)} /></Field>
        <Field label="How often" hint="The one place for this. The sequences on this channel follow it.">
          <span className="flex flex-col gap-1">
          <span className="flex flex-wrap items-center gap-2">
            {f.per && f.per !== "once" ? <Input aria-label="How many" type="number" min={1} className="w-20" value={f.count} onChange={(e) => set("count")(e.target.value)} /> : null}
            <Choice label="Per" value={f.per} none="No target" options={PER} onChange={set("per")} />
          </span>
          {(channel?.live?.sequences ?? []).map((q) => <span key={q.name} className="block text-xs text-fg-muted">Sequence {q.name}: its own Repeats is {q.own_rhythm}{f.per || channel?.target_label ? "; it follows this target while one is set." : "; used while the channel has no target."}</span>)}
          </span>
        </Field>
        {!channel?.target_label && channel?.rhythm ? <p className="text-xs text-fg-muted">Plan says: {channel.rhythm} (kept as written; set a target above to schedule it).</p> : null}
        <p className="rounded-md bg-surface-muted p-2 text-sm" role="status">{effectLine(f.count, f.per, channel)}</p>
        <Field label="Owner works it in"><Choice label="Owner works it in" value={f.works_in} none="Not set" options={worksIn} onChange={set("works_in")} /></Field>
        <Field label="Approver" hint="The chain is kept in Review and publish, Approval settings.">
          {chain.length ? (
            <span className="flex flex-col gap-1"><ChainText chains={chain} /><Link to="/marketing/pieces?dialog=approvals" className="text-xs font-medium text-accent hover:underline">Change the chain in Approval settings</Link></span>
          ) : (
            <span className="flex flex-col gap-1.5">
              <PersonChoice label="Approver" value={f.approver} onChange={set("approver")} none="Not a user (note below)" />
              {f.approver ? null : <Choice label="Approver role" value={f.approver_role} none="No role" options={ROLE_OPTIONS} onChange={set("approver_role")} />}
              <Link to="/marketing/pieces?dialog=approvals" className="text-xs font-medium text-accent hover:underline">This channel has no approval chain yet: set one in Approval settings</Link>
            </span>
          )}
        </Field>
        <Field label="Approver note"><Input value={f.approver_note} onChange={(e) => set("approver_note")(e.target.value)} /></Field>
        <Field label="Tool" hint="The tool this channel runs in. Connected tools are the ones with a connection."><ListChoice label="Tool" value={f.tool} options={tools} onChange={set("tool")} /></Field>
        <Field label="Measured by" hint="What tells us it works: a results tile, or a source of numbers."><ListChoice label="Measured by" value={f.measured_by} options={measured} onChange={set("measured_by")} /></Field>
        <Field label="Points at another motion" hint="Optional and read-only: the channel then shows that motion's own numbers instead of holding any (for example Events on Be there)."><Choice label="Points at another motion" value={f.points} none="Holds its own numbers" options={POINTS.filter((p) => p.value !== motionKey)} onChange={set("points")} /></Field>
        {channel ? null : (
          <>
            <Field label="State"><Choice label="State" value={f.state} options={states} onChange={set("state")} /></Field>
            {STOPPED.includes(f.state) ? <Field label="Why it is stopped"><Input value={f.reason} onChange={(e) => set("reason")(e.target.value)} /></Field> : null}
          </>
        )}
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}

/** Park, block, restart or move a channel. Parking or blocking asks why and then says how many open action items sit under it. */
export function StateDialog({ channel, states, onClose }: { channel: PlanChannelRow; states: PlanChoice[]; onClose: () => void }) {
  const [state, setState] = useState(channel.state);
  const [reason, setReason] = useState(channel.state_reason ?? "");
  const [error, setError] = useState<string | null>(null);
  const [flagged, setFlagged] = useState<number | null>(null);
  const refresh = useRefreshPlan();
  const set = useControlSetChannelState();
  const save = () => {
    if (STOPPED.includes(state) && !reason.trim()) { setError("Say why: a parked or blocked channel needs a reason."); return; }
    set.mutate({ channelId: channel.id, data: { state, reason: reason || null } }, {
      onSuccess: (r) => { void refresh(); if (r.open_items > 0) setFlagged(r.open_items); else { toast.success(r.resumed ? `Channel restarted: ${r.resumed} recurring ${r.resumed === 1 ? "item" : "items"} made again` : "Channel updated"); onClose(); } },
      onError: (e) => setError(problem(e, "It didn't save. Try again.")),
    });
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Park or restart ${channel.name}`} description="A parked channel stops creating recurring items. Its open items stay, flagged for you to cancel or keep."
      footer={flagged !== null ? <Button variant="primary" onClick={onClose}>Done</Button> : <>{error ? <p role="alert" className="w-full text-sm text-danger">{error}</p> : null}<Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={set.isPending} onClick={save}>Save state</Button></>}>
      {flagged !== null ? <p role="status" className="text-sm">{flagged} open action {flagged === 1 ? "item sits" : "items sit"} under this channel. They are flagged in section 3: cancel or keep each one.</p> : (
        <div className="flex flex-col gap-3">
          <Field label="State"><Choice label="State" value={state} options={states} onChange={setState} /></Field>
          {STOPPED.includes(state) ? <Field label="Why"><Input value={reason} onChange={(e) => setReason(e.target.value)} /></Field> : null}
        </div>
      )}
    </Dialog>
  );
}
