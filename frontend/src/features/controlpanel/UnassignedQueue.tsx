import { useState } from "react";

import { useControlChangeChannel, useControlChangeItem, useControlUnassigned } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import { usePutContentApprovalSettings } from "@/shared/api/generated/content/content";
import type { PlanUnassigned } from "@/shared/api/generated/model";
import { Button, Card, CardBody, CardHeader, Dialog, Field, toast } from "@/shared/ui";
import { chooseTitle } from "./chooseTitle";
import { PersonChoice, problem, useRefreshPlan } from "./forms";
import { Rows, type Col } from "./parts";

/** Pick the person a role stands for. It goes through the same writes as Edit channel, so the trail and Review log record it. */
function AssignDialog({ row, onClose }: { row: PlanUnassigned; onClose: () => void }) {
  const [person, setPerson] = useState("");
  const [error, setError] = useState<string | null>(null);
  const refresh = useRefreshPlan();
  const item = useControlChangeItem();
  const channel = useControlChangeChannel();
  const holder = usePutContentApprovalSettings();
  const done = { onSuccess: () => { toast.success("Assigned"); void refresh(); onClose(); }, onError: (e: unknown) => setError(problem(e, "It didn't save. Try again.")) };
  const save = () => {
    if (!person) { setError("Pick a person."); return; }
    if (row.kind === "chain") { holder.mutate({ data: { role_holders: { [row.role]: person } as never } }, done); return; }
    const owner = row.side === "owner";
    if (row.kind === "item") item.mutate({ key: row.motion_key, itemId: row.id, data: owner ? { owner_id: person } : { approver_id: person } }, done);
    else channel.mutate({ channelId: row.id, data: owner ? { owner_user_id: person } : { approver_user_id: person } }, done);
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={chooseTitle(row.role_label)} description={`${row.title}: the ${row.side} is a role (${row.role_label}). Pick the person it means.`}
      footer={<>{error ? <p role="alert" className="w-full text-sm text-danger">{error}</p> : null}<Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={item.isPending || channel.isPending || holder.isPending} onClick={save}>Assign</Button></>}>
      <Field label="Person"><PersonChoice label="Person" value={person} onChange={setPerson} none="Pick a person" /></Field>
    </Dialog>
  );
}

/** Owners and approvers that are still only a role: nothing is lost, but nobody is on the hook until an admin picks a person. */
export function UnassignedQueue() {
  const queue = useControlUnassigned().data ?? [];
  const [picked, setPicked] = useState<PlanUnassigned | null>(null);
  const cols: Col<PlanUnassigned>[] = [
    { head: "What", cell: (r) => <span className="font-medium">{r.title}<span className="block text-xs font-normal text-fg-muted">{r.kind === "channel" ? "Channel" : r.kind === "chain" ? "Approval step" : "Action item"} in {r.motion_name}</span></span> },
    { head: "Needs", cell: (r) => `${r.role_label} as ${r.side}` },
    { head: "", cell: (r) => <Button variant="ghost" size="sm" onClick={() => setPicked(r)}>Choose a person</Button> },
  ];
  return (
    <Card>
      <CardHeader title={`Needs a person (${queue.length})`} />
      <CardBody className="flex flex-col gap-2">
        <p className="text-sm text-fg-muted">An owner or approver set as a role waits here until someone is chosen.</p>
        <Rows cols={cols} rows={queue} keyOf={(r) => `${r.kind}-${r.id}-${r.side}`} empty="Every role has a person." grid="md:grid-cols-[minmax(0,2fr)_minmax(0,1.2fr)_9rem]" />
      </CardBody>
      {picked ? <AssignDialog row={picked} onClose={() => setPicked(null)} /> : null}
    </Card>
  );
}
