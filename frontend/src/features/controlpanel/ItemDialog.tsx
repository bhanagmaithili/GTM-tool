import { useState } from "react";

import { useControlAddItem, useControlCampaignChoices, useControlChangeItem } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { PlanChannelRow, PlanItemRow } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, toast } from "@/shared/ui";
import { AccountPicker, type PickedAccount } from "@/features/accounts/AccountPicker";
import { Choice, PersonChoice, ROLE_OPTIONS, dayOf, dueOf, problem, useRefreshPlan } from "./forms";

const TYPES = [{ value: "task", label: "Task" }, { value: "content", label: "Content" }, { value: "campaign", label: "Campaign" }, { value: "event_checklist", label: "Event checklist item" }, { value: "conversion_fix", label: "Conversion fix" }];
const SOURCES = [{ value: "person", label: "Person" }, { value: "audit_finding", label: "Audit finding" }, { value: "sequence", label: "Sequence" }, { value: "checklist", label: "Checklist" }];
const STATUSES = [{ value: "todo", label: "To do" }, { value: "in_review", label: "In review" }, { value: "blocked", label: "Blocked" }, { value: "ready_to_post", label: "Ready to post" }];
const OPEN_STATUS = new Set(STATUSES.map((x) => x.value));
const REPEATS = [{ value: "weekly", label: "Every week" }, { value: "fortnightly", label: "Every fortnight" }, { value: "twice_weekly", label: "Twice a week" }, { value: "three_weekly", label: "Three times a week" }, { value: "monthly", label: "Every month" }];

/** Add an action item under the motion, or edit, reassign and re-date one. It is a Marketing task, so it lands in its owner's My day and Tasks. */
export function ItemDialog({ motionKey, channels, item, onClose }: { motionKey: string; channels: PlanChannelRow[]; item?: PlanItemRow; onClose: () => void }) {
  const [f, setF] = useState({
    title: item?.title ?? "", channel: item?.channel ?? "", owner: item?.owner?.id ?? "", approver: item?.approver?.id ?? "", due: dayOf(item?.due_at), done_when: item?.done_when ?? "",
    type: item?.item_type ?? "task", owner_role: item?.owner_role ?? "", approver_role: item?.approver_role ?? "", campaign: item?.campaign_ref ?? "", source: "person", source_ref: "", status: item && OPEN_STATUS.has(item.status) ? item.status : "todo", repeats: item?.recurrence ?? "",
  });
  const [account, setAccount] = useState<PickedAccount | null>(item?.account_id ? { id: item.account_id, name: "Linked account" } : null);
  const [error, setError] = useState<string | null>(null);
  const refresh = useRefreshPlan();
  const campaigns = useControlCampaignChoices({ query: { enabled: f.type === "campaign" } });
  const add = useControlAddItem();
  const change = useControlChangeItem();
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v });
  const done = { onSuccess: () => { toast.success(item ? "Action item saved" : "Action item added"); void refresh(); onClose(); }, onError: (e: unknown) => setError(problem(e, "It didn't save. Try again.")) };
  const save = () => {
    if (!f.title.trim()) { setError("An action item needs a title."); return; }
    const shared = { title: f.title, channel: f.channel || null, approver_id: f.approver || null, due_at: dueOf(f.due), done_when: f.done_when || null, recurrence: (f.repeats || null) as "weekly" | null, status: f.status as "todo", owner_role: f.owner ? (item?.owner_role ?? null) : f.owner_role || null, approver_role: f.approver ? (item?.approver_role ?? null) : f.approver_role || null, ...(account ? { account_id: account.id } : {}), ...(f.type === "campaign" ? { campaign_ref: f.campaign || null } : {}) };
    if (item) {
      if (!f.owner) { setError("An action item needs an owner."); return; }
      change.mutate({ key: motionKey, itemId: item.id, data: { ...shared, owner_id: f.owner } }, done);
    } else add.mutate({ key: motionKey, data: { ...shared, owner_id: f.owner || null, item_type: f.type as "task", source: f.source as "person", source_ref: f.source_ref || null } }, done);
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={item ? "Edit action item" : "Add action item"} description="Saving files it under this motion and puts it on its owner's My day and Tasks."
      footer={<>{error ? <p role="alert" className="w-full text-sm text-danger">{error}</p> : null}<Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={add.isPending || change.isPending} onClick={save}>Save action item</Button></>}>
      <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <Field label="Action item"><Input value={f.title} onChange={(e) => set("title")(e.target.value)} /></Field>
        <Field label="Channel"><Choice label="Channel" value={f.channel} none="No channel" options={channels.map((c) => ({ value: c.name, label: c.name }))} onChange={set("channel")} /></Field>
        <Field label="Owner"><PersonChoice label="Owner" value={f.owner} onChange={set("owner")} none={item ? "Pick an owner" : "Me"} /></Field>
        {f.owner ? null : <Field label="Owner role" hint="If no person is picked: Account owner follows the linked account; other roles wait on the Overview queue until an admin picks a person."><Choice label="Owner role" value={f.owner_role} none="No role" options={ROLE_OPTIONS} onChange={set("owner_role")} /></Field>}
        <Field label="Approver"><PersonChoice label="Approver" value={f.approver} onChange={set("approver")} none="No approver" /></Field>
        {f.approver ? null : <Field label="Approver role"><Choice label="Approver role" value={f.approver_role} none="No role" options={ROLE_OPTIONS} onChange={set("approver_role")} /></Field>}
        {f.owner_role === "account_owner" || f.approver_role === "account_owner" ? <Field label="Linked account" hint="The client account whose owner the role means."><AccountPicker value={account} onChange={setAccount} /></Field> : null}
        <Field label="Due"><Input type="date" value={f.due} onChange={(e) => set("due")(e.target.value)} /></Field>
        {item ? null : <Field label="Type" hint="Content also opens a draft in Review and send."><Choice label="Type" value={f.type} options={TYPES} onChange={set("type")} /></Field>}
        {f.type === "campaign" ? <Field label="Linked campaign" hint="Optional, read-only: it points at an outreach campaign or a marketing run and changes nothing there."><Choice label="Linked campaign" value={f.campaign} none="No linked campaign" options={(campaigns.data ?? []).map((c) => ({ value: c.ref, label: `${c.kind_label}: ${c.name}` }))} onChange={set("campaign")} /></Field> : null}
        {item?.status === "done" || item?.status === "needs_approval" ? null : <Field label="Status"><Choice label="Status" value={f.status} options={STATUSES} onChange={set("status")} /></Field>}
        {item ? null : <Field label="Source"><Choice label="Source" value={f.source} options={SOURCES} onChange={set("source")} /></Field>}
        {item || f.source === "person" ? null : <Field label="Source reference"><Input value={f.source_ref} onChange={(e) => set("source_ref")(e.target.value)} /></Field>}
        <Field label="Done when"><Input value={f.done_when} onChange={(e) => set("done_when")(e.target.value)} /></Field>
        <Field label="Repeats"><Choice label="Repeats" value={f.repeats} none="Does not repeat" options={REPEATS} onChange={set("repeats")} /></Field>
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
