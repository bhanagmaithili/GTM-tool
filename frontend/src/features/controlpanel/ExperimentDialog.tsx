import { useState } from "react";

import { useControlAddExperiment, useControlChangeExperiment } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { PlanChannelRow, PlanExperiment } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, Textarea, toast } from "@/shared/ui";
import { Choice, PersonChoice, problem, useRefreshPlan } from "./forms";

export const MEASURES = [{ value: "leads_by_landing_page", label: "Leads by landing page (per group)" }];
export const DECISIONS = [{ value: "adopt", label: "Adopt it" }, { value: "drop", label: "Drop it" }, { value: "extend", label: "Extend the test" }, { value: "repeat", label: "Repeat it" }];

/** Write down an experiment, edit it, record what came out and decide. A decision needs the result. */
export function ExperimentDialog({ motionKey, channels, experiment, onClose }: { motionKey: string; channels: PlanChannelRow[]; experiment?: PlanExperiment; onClose: () => void }) {
  const [f, setF] = useState({
    name: experiment?.name ?? "", hypothesis: experiment?.hypothesis ?? "", change: experiment?.change ?? "", channel: experiment?.channel_id ?? "", starts: experiment?.starts_on ?? "", ends: experiment?.ends_on ?? "",
    metric: experiment?.metric ?? "", measure: experiment?.crm_measure ?? "", owner: experiment?.owner?.id ?? "", result: experiment?.result ?? "", decision: experiment?.decision ?? "",
  });
  const [groups, setGroups] = useState<{ label: string; pattern: string }[]>((experiment?.groups ?? []).map((g) => ({ label: g.label, pattern: g.pattern })));
  const [error, setError] = useState<string | null>(null);
  const refresh = useRefreshPlan();
  const add = useControlAddExperiment();
  const change = useControlChangeExperiment();
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v });
  const done = { onSuccess: () => { toast.success(experiment ? "Experiment saved" : "Experiment added"); void refresh(); onClose(); }, onError: (e: unknown) => setError(problem(e, "It didn't save. Try again.")) };
  const save = () => {
    if (!f.hypothesis.trim()) { setError("An experiment needs a hypothesis."); return; }
    if (f.decision && !f.result.trim()) { setError("Write down the result before deciding."); return; }
    const kept = groups.filter((g) => g.label.trim() || g.pattern.trim());
    if (kept.some((g) => !g.label.trim() || !g.pattern.trim().startsWith("/"))) { setError("Each group needs a label and a page path that starts with / (for example /compare/*)."); return; }
    const shared = { name: f.name || null, groups: kept.map((g) => ({ label: g.label.trim(), pattern: g.pattern.trim() })), crm_measure: f.measure || null, hypothesis: f.hypothesis, change: f.change || null, channel_id: f.channel || null, starts_on: f.starts || null, ends_on: f.ends || null, metric: f.metric || null, owner_user_id: f.owner || null };
    if (experiment) change.mutate({ experimentId: experiment.id, data: { ...shared, result: f.result || null, decision: (f.decision || null) as "adopt" | null } }, done);
    else add.mutate({ key: motionKey, data: shared }, done);
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={experiment ? "Edit experiment" : "Add experiment"} description="Write down what you believe, what you change and how you will know. Nothing is sent from here."
      footer={<>{error ? <p role="alert" className="w-full text-sm text-danger">{error}</p> : null}<Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={add.isPending || change.isPending} onClick={save}>Save experiment</Button></>}>
      <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <Field label="Name"><Input value={f.name} onChange={(e) => set("name")(e.target.value)} placeholder="Comparison vs category pages" /></Field>
        <Field label="Hypothesis"><Textarea rows={2} value={f.hypothesis} onChange={(e) => set("hypothesis")(e.target.value)} placeholder="Shorter titles will lift clicks" /></Field>
        <Field label="What we change"><Textarea rows={2} value={f.change} onChange={(e) => set("change")(e.target.value)} /></Field>
        <Field label="Channel"><Choice label="Channel" value={f.channel} none="The whole motion" options={channels.map((c) => ({ value: c.id, label: c.name }))} onChange={set("channel")} /></Field>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Starts"><Input type="date" value={f.starts} onChange={(e) => set("starts")(e.target.value)} /></Field>
          <Field label="Ends"><Input type="date" value={f.ends} onChange={(e) => set("ends")(e.target.value)} /></Field>
        </div>
        <Field label="Metric we watch"><Input value={f.metric} onChange={(e) => set("metric")(e.target.value)} /></Field>
        <fieldset className="flex flex-col gap-2 rounded-md border border-line-subtle p-3">
          <legend className="px-1 text-xs text-fg-muted">Groups compared (each a landing page path, up to 6)</legend>
          {groups.map((g, i) => (
            <div key={i} className="grid grid-cols-1 gap-2 sm:grid-cols-[1fr_1fr_auto]">
              <Input aria-label={`Group ${i + 1} label`} placeholder="Comparison pages" value={g.label} onChange={(e) => setGroups(groups.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))} />
              <Input aria-label={`Group ${i + 1} page path`} placeholder="/compare/*" value={g.pattern} onChange={(e) => setGroups(groups.map((x, j) => (j === i ? { ...x, pattern: e.target.value } : x)))} />
              <Button type="button" size="sm" variant="ghost" onClick={() => setGroups(groups.filter((_, j) => j !== i))}>Remove group {i + 1}</Button>
            </div>
          ))}
          {groups.length < 6 ? <Button type="button" size="sm" className="self-start" onClick={() => setGroups([...groups, { label: "", pattern: "" }])}>Add a group</Button> : null}
        </fieldset>
        <Field label="Measured by (CRM)" hint="Leads by landing page counts the leads each group brought in, between the dates."><Choice label="Measured by" value={f.measure} none="Not measured by the CRM" options={MEASURES} onChange={set("measure")} /></Field>
        <Field label="Owner"><PersonChoice label="Owner" value={f.owner} onChange={set("owner")} none="No owner" /></Field>
        {experiment ? (
          <>
            <Field label="Result"><Textarea rows={2} value={f.result} onChange={(e) => set("result")(e.target.value)} /></Field>
            <Field label="Decision"><Choice label="Decision" value={f.decision} none="Not decided" options={DECISIONS} onChange={set("decision")} /></Field>
          </>
        ) : null}
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
