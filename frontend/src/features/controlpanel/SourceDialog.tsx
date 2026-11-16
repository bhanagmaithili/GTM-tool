import { useState } from "react";

import { useControlAddSource, useControlChangeSource, useControlRemoveSource } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { PlanSourceRow } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, Textarea, toast } from "@/shared/ui";
import { Choice, problem, useRefreshPlan } from "./forms";
import { RuleBuilder, formatRule, parseRule, type Condition } from "./RuleBuilder";

const REACHES = [{ value: "yes", label: "Yes" }, { value: "partly", label: "Partly" }, { value: "no", label: "No" }];

/** Add a lead source, or change it and map it to a lead field so its leads are counted. */
export function SourceDialog({ motionKey, source, fields = [], fixed = {}, onClose }: { motionKey: string; source?: PlanSourceRow; fields?: string[]; fixed?: Record<string, string[]>; onClose: () => void }) {
  const [f, setF] = useState({ source: source?.source ?? "", capture: source?.capture_method ?? "", reaches: source?.reaches_crm ?? "no", key: source?.attribution_key ?? "", note: source?.note ?? "" });
  const [rule, setRule] = useState<Condition[]>(parseRule(source?.attribution_key));
  const [error, setError] = useState<string | null>(null);
  const refresh = useRefreshPlan();
  const add = useControlAddSource();
  const change = useControlChangeSource();
  const remove = useControlRemoveSource();
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v });
  const done = { onSuccess: () => { toast.success(source ? "Lead source saved" : "Lead source added"); void refresh(); onClose(); }, onError: (e: unknown) => setError(problem(e, "It didn't save. Try again.")) };
  const save = () => {
    if (!f.source.trim()) { setError("A lead source needs a name."); return; }
    const data = { source: f.source, capture_method: f.capture || null, reaches_crm: f.reaches as "yes", attribution_key: formatRule(rule) || null, note: f.note || null };
    if (source) change.mutate({ sourceId: source.id, data }, done);
    else add.mutate({ key: motionKey, data }, done);
  };
  const drop = () => source && remove.mutate({ sourceId: source.id }, { onSuccess: () => { toast.success("Lead source removed"); void refresh(); onClose(); }, onError: (e) => setError(problem(e, "It wasn't removed. Try again.")) });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={source ? "Edit lead source" : "Add lead source"} description="Map it to a lead field, for example utm_source=linkedin, and its leads are counted."
      footer={<>{error ? <p role="alert" className="w-full text-sm text-danger">{error}</p> : null}{source ? <Button variant="danger" loading={remove.isPending} onClick={drop}>Remove</Button> : null}<Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={add.isPending || change.isPending} onClick={save}>Save lead source</Button></>}>
      <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <Field label="Where the lead comes from"><Input value={f.source} onChange={(e) => set("source")(e.target.value)} /></Field>
        <Field label="How it is captured today"><Textarea rows={2} value={f.capture} onChange={(e) => set("capture")(e.target.value)} /></Field>
        <Field label="Reaches the CRM"><Choice label="Reaches the CRM" value={f.reaches} options={REACHES} onChange={set("reaches")} /></Field>
        <Field label="Counted by" hint="Pick the lead fields its leads are counted by. Use more than one condition when all of them must hold; a source that is a record, not a lead field, stays empty."><RuleBuilder value={rule} onChange={setRule} fields={fields} fixed={fixed} /></Field>
        <Field label="Note"><Textarea rows={2} value={f.note} onChange={(e) => set("note")(e.target.value)} /></Field>
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
