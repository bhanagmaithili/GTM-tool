import { useState } from "react";

import { useControlAddChannel, useControlChangeChannel, useControlSetChannelState } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { PlanChannelRow, PlanChoice } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, toast } from "@/shared/ui";
import { Choice, PersonChoice, ROLE_OPTIONS, problem, useRefreshPlan } from "./forms";

type Common = { motionKey: string; states: PlanChoice[]; worksIn: PlanChoice[]; onClose: () => void };
const STOPPED = ["parked", "blocked"];
const POINTS = [{ value: "events", label: "Events" }, { value: "be-found", label: "A. Be found" }, { value: "be-there", label: "B. Be there" }, { value: "abm", label: "C. ABM hunt list" }, { value: "advocacy", label: "D. Advocacy and upsells" }];

/** Add a channel to the motion, or edit every field of one (the state has its own Park or restart dialog, so a park always carries its reason). */
export function ChannelDialog({ channel, motionKey, states, worksIn, onClose }: Common & { channel?: PlanChannelRow }) {
  const [f, setF] = useState({
    name: channel?.name ?? "", owner: channel?.owner?.id ?? "", owner_note: channel?.owner_note ?? "", owner_role: channel?.owner_role ?? "", points: channel?.points_to_motion ?? "", approver_role: channel?.approver_role ?? "", rhythm: channel?.rhythm ?? "", works_in: channel?.works_in ?? "",
    approver: channel?.approver?.id ?? "", approver_note: channel?.approver_note ?? "", tool: channel?.tool ?? "", measured_by: channel?.measured_by ?? "",
    state: channel?.state ?? "planned", reason: channel?.state_reason ?? "",
  });
  const [error, setError] = useState<string | null>(null);
  const refresh = useRefreshPlan();
  const add = useControlAddChannel();
  const change = useControlChangeChannel();
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v });
  const body = {
    name: f.name, owner_user_id: f.owner || null, owner_note: f.owner_note || null, points_to_motion: f.points || null, owner_role: f.owner ? null : f.owner_role || null, approver_role: f.approver ? null : f.approver_role || null, rhythm: f.rhythm || null, works_in: f.works_in || null, approver_user_id: f.approver || null,
    approver_note: f.approver_note || null, tool: f.tool || null, measured_by: f.measured_by || null,
  };
  const done = { onSuccess: () => { toast.success(channel ? "Channel saved" : "Channel added"); void refresh(); onClose(); }, onError: (e: unknown) => setError(problem(e, "It didn't save. Try again.")) };
  const save = () => {
    if (!f.name.trim()) { setError("A channel needs a name."); return; }
    if (channel) change.mutate({ channelId: channel.id, data: body }, done);
    else add.mutate({ key: motionKey, data: { ...body, state: f.state, state_reason: f.reason || null } }, done);
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={channel ? `Edit ${channel.name}` : "Add channel"} description="Owners see their action items on their own pages. Nothing is sent from here."
      footer={<>{error ? <p role="alert" className="w-full text-sm text-danger">{error}</p> : null}<Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={add.isPending || change.isPending} onClick={save}>Save channel</Button></>}>
      <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <Field label="Channel"><Input value={f.name} onChange={(e) => set("name")(e.target.value)} /></Field>
        <Field label="Owner"><PersonChoice label="Owner" value={f.owner} onChange={set("owner")} none="Not a user (note below)" /></Field>
        {f.owner ? null : <Field label="Owner role"><Choice label="Owner role" value={f.owner_role} none="No role" options={ROLE_OPTIONS} onChange={set("owner_role")} /></Field>}
        <Field label="Owner note" hint="For an owner who is not a user, such as Demo team or To assign."><Input value={f.owner_note} onChange={(e) => set("owner_note")(e.target.value)} /></Field>
        <Field label="Points at another motion" hint="Optional and read-only: the channel then shows that motion's own numbers instead of holding any (for example Events on Be there)."><Choice label="Points at another motion" value={f.points} none="Holds its own numbers" options={POINTS} onChange={set("points")} /></Field>
        <Field label="Rhythm"><Input value={f.rhythm} onChange={(e) => set("rhythm")(e.target.value)} /></Field>
        <Field label="Owner works it in"><Choice label="Owner works it in" value={f.works_in} none="Not set" options={worksIn} onChange={set("works_in")} /></Field>
        <Field label="Approver"><PersonChoice label="Approver" value={f.approver} onChange={set("approver")} none="Not a user (note below)" /></Field>
        {f.approver ? null : <Field label="Approver role"><Choice label="Approver role" value={f.approver_role} none="No role" options={ROLE_OPTIONS} onChange={set("approver_role")} /></Field>}
        <Field label="Approver note"><Input value={f.approver_note} onChange={(e) => set("approver_note")(e.target.value)} /></Field>
        <Field label="Tool"><Input value={f.tool} onChange={(e) => set("tool")(e.target.value)} /></Field>
        <Field label="Measured by"><Input value={f.measured_by} onChange={(e) => set("measured_by")(e.target.value)} /></Field>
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
