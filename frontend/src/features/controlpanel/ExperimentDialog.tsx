import { useState } from "react";

import { useControlAddExperiment, useControlChangeExperiment } from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { PlanChannelRow, PlanExperiment } from "@/shared/api/generated/model";
import { Button, Dialog, Field, Input, Textarea, toast } from "@/shared/ui";
import { Choice, PersonChoice, problem, useRefreshPlan } from "./forms";

export const DECISIONS = [{ value: "adopt", label: "Adopt it" }, { value: "drop", label: "Drop it" }, { value: "extend", label: "Extend the test" }, { value: "repeat", label: "Repeat it" }];

/** Write down an experiment, edit it, record what came out and decide. A decision needs the result. */
export function ExperimentDialog({ motionKey, channels, experiment, onClose }: { motionKey: string; channels: PlanChannelRow[]; experiment?: PlanExperiment; onClose: () => void }) {
  const [f, setF] = useState({
    hypothesis: experiment?.hypothesis ?? "", change: experiment?.change ?? "", channel: experiment?.channel_id ?? "", starts: experiment?.starts_on ?? "", ends: experiment?.ends_on ?? "",
    metric: experiment?.metric ?? "", owner: experiment?.owner?.id ?? "", result: experiment?.result ?? "", decision: experiment?.decision ?? "",
  });
  const [error, setError] = useState<string | null>(null);
  const refresh = useRefreshPlan();
  const add = useControlAddExperiment();
  const change = useControlChangeExperiment();
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v });
  const done = { onSuccess: () => { toast.success(experiment ? "Experiment saved" : "Experiment added"); void refresh(); onClose(); }, onError: (e: unknown) => setError(problem(e, "It didn't save. Try again.")) };
  const save = () => {
    if (!f.hypothesis.trim()) { setError("An experiment needs a hypothesis."); return; }
    if (f.decision && !f.result.trim()) { setError("Write down the result before deciding."); return; }
    const shared = { hypothesis: f.hypothesis, change: f.change || null, channel_id: f.channel || null, starts_on: f.starts || null, ends_on: f.ends || null, metric: f.metric || null, owner_user_id: f.owner || null };
    if (experiment) change.mutate({ experimentId: experiment.id, data: { ...shared, result: f.result || null, decision: (f.decision || null) as "adopt" | null } }, done);
    else add.mutate({ key: motionKey, data: shared }, done);
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={experiment ? "Edit experiment" : "Add experiment"} description="Write down what you believe, what you change and how you will know. Nothing is sent from here."
      footer={<>{error ? <p role="alert" className="w-full text-sm text-danger">{error}</p> : null}<Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={add.isPending || change.isPending} onClick={save}>Save experiment</Button></>}>
      <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <Field label="Hypothesis"><Textarea rows={2} value={f.hypothesis} onChange={(e) => set("hypothesis")(e.target.value)} placeholder="Shorter titles will lift clicks" /></Field>
        <Field label="What we change"><Textarea rows={2} value={f.change} onChange={(e) => set("change")(e.target.value)} /></Field>
        <Field label="Channel"><Choice label="Channel" value={f.channel} none="The whole motion" options={channels.map((c) => ({ value: c.id, label: c.name }))} onChange={set("channel")} /></Field>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Starts"><Input type="date" value={f.starts} onChange={(e) => set("starts")(e.target.value)} /></Field>
          <Field label="Ends"><Input type="date" value={f.ends} onChange={(e) => set("ends")(e.target.value)} /></Field>
        </div>
        <Field label="Metric we watch"><Input value={f.metric} onChange={(e) => set("metric")(e.target.value)} /></Field>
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
