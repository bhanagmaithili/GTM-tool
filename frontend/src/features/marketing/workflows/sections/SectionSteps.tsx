import { Plus } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import type { PersonRef, TemplateStep, WorkflowChannelDetail } from "@/shared/api/generated/model";
import { Button, Skeleton, toast } from "@/shared/ui";
import { AgentModeSwitch } from "./AgentModeSwitch";
import { StepRow } from "./StepRow";
import { problem, useChannelTemplate } from "./useChannelTemplate";

const scheduleOf = (data: WorkflowChannelDetail): string | null => { const audit = data.sections.find((s) => s.name === "Audit"); const run = (audit?.values as Record<string, unknown> | undefined)?.run ?? audit?.fields?.find((f) => f.key === "run")?.default; return typeof run === "string" ? run : null; }; // the Audit section's Run value (or its default): what an automatic audit step runs on

// Removing a step re-points a send-back: one that pointed at the removed step is cleared, one that pointed past it moves up by one.
const removeAt = (list: TemplateStep[], at: number): TemplateStep[] => list.filter((_, n) => n !== at).map((s) => (s.send_back_to ? { ...s, send_back_to: s.send_back_to === at + 1 ? null : s.send_back_to > at + 1 ? s.send_back_to - 1 : s.send_back_to } : s));

/** Workflow steps of the channel's template: kind, label, person, days after the period starts, approver (approve steps) and Studio agent (agent steps). Saves with the rest of the template. Starts nothing. */
export function SectionSteps({ data, readOnly, onPatch, resetKey }: { data: WorkflowChannelDetail; readOnly: boolean; onPatch?: (patch: { template: { steps: TemplateStep[] } } | null) => void; resetKey?: number }) {
  const { view, query, save, saving } = useChannelTemplate(data.channel.id);
  const [steps, setSteps] = useState<TemplateStep[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const patchRef = useRef(onPatch);
  patchRef.current = onPatch;
  useEffect(() => { setSteps(null); }, [view, resetKey]); // a new answer from the server, or the page's Cancel, drops the local draft
  useEffect(() => { patchRef.current?.(steps === null ? null : { template: { steps } }); }, [steps]); // with onPatch the page's one Save setup saves them
  if (query.isPending) return <Skeleton className="h-40 w-full" />;
  if (query.isError || !view) return <p role="alert" className="text-sm text-danger">{problem(query.error)}</p>;
  const locked = readOnly || !view.editable;
  const list = steps ?? view.template.steps ?? [];
  const people: PersonRef[] = data.people;
  const set = (i: number, patch: Partial<TemplateStep>) => setSteps(list.map((s, n) => (n === i ? { ...s, ...patch } : s)));
  const move = (i: number, by: number) => { const next = [...list]; const [item] = next.splice(i, 1); next.splice(i + by, 0, item); setSteps(next.map((s) => ({ ...s, send_back_to: null }))); }; // a send-back points at a position, so moving steps clears them: set them again
    const reset = () => setSteps(view.defaults.steps ?? []);
  const onSave = () => { setError(null); save({ steps: list }, { onSuccess: () => toast.success("Steps saved. Nothing was started."), onError: setError }); };
  return (
    <section className="flex flex-col gap-3" aria-label="Workflow steps">
      <p className="text-xs text-fg-muted">{view.saved ? "These are this channel's own steps." : "These are the type's default steps. Saving makes them this channel's own."} Each new piece gets its own copy; days count from the start of its slot.</p>
      <AgentModeSwitch data={data} />
      {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
      <ol className="flex flex-col gap-2" aria-label="Template steps">
        {list.map((s, i) => (
          <StepRow key={i} step={s} index={i} count={list.length} steps={list} people={people} options={view.options} locked={locked} allowAgent={view.allow_agent !== false} ownerName={data.channel.owner?.name} schedule={scheduleOf(data)} onChange={(patch) => set(i, patch)} onMove={(by) => move(i, by)} onRemove={() => setSteps(removeAt(list, i))} />
        ))}
      </ol>
      {locked ? <p className="text-xs text-fg-muted">{view.editable ? "Only marketing admins change the steps." : "Phase 2/3: this type's steps are shown read-only."}</p> : (
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" size="sm" disabled={list.length >= 20} onClick={() => setSteps([...list, { kind: view.allow_agent === false ? "review" : "agent", offset_days: 0 }])}><Plus className="size-3.5" /> Add a step</Button>
          <Button variant="ghost" size="sm" onClick={reset}>Use the type's default steps</Button>
          {onPatch ? null : <><span className="ml-auto self-center text-xs text-fg-muted">Save steps saves this section only.</span>
          <Button variant="primary" size="sm" disabled={steps === null || list.length === 0} loading={saving} onClick={onSave}>Save steps</Button></>}
        </div>
      )}
    </section>
  );
}
