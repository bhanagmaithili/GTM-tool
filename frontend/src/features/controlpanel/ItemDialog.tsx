import { useState } from "react";

import { useControlAddItem, useControlChangeItem } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { PlanChannelRow, PlanItemRow } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, toast } from "@/shared/ui";
import { Choice, PersonChoice, dayOf, dueOf, problem, useRefreshPlan } from "./forms";

const TYPES = [{ value: "task", label: "Task" }, { value: "content", label: "Content" }, { value: "campaign", label: "Campaign" }, { value: "conversion_fix", label: "Conversion fix" }];
const REPEATS = [{ value: "weekly", label: "Every week" }, { value: "monthly", label: "Every month" }];

/** Add an action item under the motion, or edit, reassign and re-date one. It is a Marketing task, so it lands in its owner's My day and Tasks. */
export function ItemDialog({ motionKey, channels, item, onClose }: { motionKey: string; channels: PlanChannelRow[]; item?: PlanItemRow; onClose: () => void }) {
  const [f, setF] = useState({
    title: item?.title ?? "", channel: item?.channel ?? "", owner: item?.owner?.id ?? "", approver: item?.approver?.id ?? "", due: dayOf(item?.due_at), done_when: item?.done_when ?? "",
    type: "task", repeats: "",
  });
  const [error, setError] = useState<string | null>(null);
  const refresh = useRefreshPlan();
  const add = useControlAddItem();
  const change = useControlChangeItem();
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v });
  const done = { onSuccess: () => { toast.success(item ? "Action item saved" : "Action item added"); void refresh(); onClose(); }, onError: (e: unknown) => setError(problem(e, "It didn't save. Try again.")) };
  const save = () => {
    if (!f.title.trim()) { setError("An action item needs a title."); return; }
    const shared = { title: f.title, channel: f.channel || null, approver_id: f.approver || null, due_at: dueOf(f.due), done_when: f.done_when || null, recurrence: (f.repeats || null) as "weekly" | null };
    if (item) {
      if (!f.owner) { setError("An action item needs an owner."); return; }
      change.mutate({ key: motionKey, itemId: item.id, data: { ...shared, owner_id: f.owner } }, done);
    } else add.mutate({ key: motionKey, data: { ...shared, owner_id: f.owner || null, item_type: f.type as "task" } }, done);
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={item ? "Edit action item" : "Add action item"} description="Saving files it under this motion and puts it on its owner's My day and Tasks."
      footer={<>{error ? <p role="alert" className="w-full text-sm text-danger">{error}</p> : null}<Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={add.isPending || change.isPending} onClick={save}>Save action item</Button></>}>
      <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <Field label="Action item"><Input value={f.title} onChange={(e) => set("title")(e.target.value)} /></Field>
        <Field label="Channel"><Choice label="Channel" value={f.channel} none="No channel" options={channels.map((c) => ({ value: c.name, label: c.name }))} onChange={set("channel")} /></Field>
        <Field label="Owner"><PersonChoice label="Owner" value={f.owner} onChange={set("owner")} none={item ? "Pick an owner" : "Me"} /></Field>
        <Field label="Approver"><PersonChoice label="Approver" value={f.approver} onChange={set("approver")} none="No approver" /></Field>
        <Field label="Due"><Input type="date" value={f.due} onChange={(e) => set("due")(e.target.value)} /></Field>
        {item ? null : <Field label="Type"><Choice label="Type" value={f.type} options={TYPES} onChange={set("type")} /></Field>}
        <Field label="Done when"><Input value={f.done_when} onChange={(e) => set("done_when")(e.target.value)} /></Field>
        <Field label="Repeats"><Choice label="Repeats" value={f.repeats} none="Does not repeat" options={REPEATS} onChange={set("repeats")} /></Field>
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
