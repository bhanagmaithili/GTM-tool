import { useState } from "react";

import { useControlChangeMotion } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { PlanMotionHeader } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, Textarea, toast } from "@/shared/ui";
import { PersonChoice, problem, useRefreshPlan } from "./forms";

/** Change the motion's lead, goal and purpose. Each change is logged in the Review log. */
export function MotionDialog({ header, onClose }: { header: PlanMotionHeader; onClose: () => void }) {
  const [lead, setLead] = useState(header.leads[0]?.id ?? "");
  const [note, setNote] = useState(header.lead_note ?? "");
  const [goal, setGoal] = useState(header.goal ?? "");
  const [purpose, setPurpose] = useState(header.purpose ?? "");
  const [error, setError] = useState<string | null>(null);
  const refresh = useRefreshPlan();
  const change = useControlChangeMotion();
  const save = () => change.mutate({ key: header.key, data: { lead_user_ids: lead ? [lead] : [], lead_note: note || null, goal: goal || null, purpose: purpose || null } }, {
    onSuccess: () => { toast.success("Motion saved"); void refresh(); onClose(); }, onError: (e) => setError(problem(e, "It didn't save. Try again.")),
  });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Edit ${header.name}`} description="A motion with two leads keeps its second one in the note."
      footer={<>{error ? <p role="alert" className="w-full text-sm text-danger">{error}</p> : null}<Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={change.isPending} onClick={save}>Save motion</Button></>}>
      <div className="flex flex-col gap-3">
        <Field label="Motion lead"><PersonChoice label="Motion lead" value={lead} onChange={setLead} none="Not a user (note below)" /></Field>
        <Field label="Lead note"><Input value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        <Field label="Goal"><Textarea rows={2} value={goal} onChange={(e) => setGoal(e.target.value)} /></Field>
        <Field label="Purpose"><Textarea rows={3} value={purpose} onChange={(e) => setPurpose(e.target.value)} /></Field>
      </div>
    </Dialog>
  );
}
