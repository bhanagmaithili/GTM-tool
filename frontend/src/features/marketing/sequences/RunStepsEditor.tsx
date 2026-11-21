import { ArrowDown, ArrowUp } from "lucide-react";
import { useEffect, useState } from "react";

import { getGetRunStepsQueryKey, useChangeRunSteps, useGetRunSteps } from "@/shared/api/generated/content/content";
import type { RunStepItem } from "@/shared/api/generated/model";
import { useQueryClient } from "@tanstack/react-query";
import { Button, Input, toast } from "@/shared/ui";

/** This period's own steps: move a step up or down, switch it off, or give it another name. Shown only for a period that has its own copy of the steps (its channel is on the new flow); any other period shows nothing here. A step that is already done stays put. Nothing is sent or started from here. */
export function RunStepsEditor({ runId, canEdit }: { runId: string; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const read = useGetRunSteps(runId);
  const change = useChangeRunSteps();
  const [draft, setDraft] = useState<RunStepItem[]>([]);
  useEffect(() => setDraft(read.data?.steps ?? []), [read.data]);
  if (!read.data?.editable) return null;
  const dirty = JSON.stringify(draft) !== JSON.stringify(read.data.steps);
  const move = (at: number, by: number) => setDraft((list) => {
    const next = [...list];
    [next[at], next[at + by]] = [next[at + by], next[at]];
    return next;
  });
  const edit = (id: string, patch: Partial<RunStepItem>) => setDraft((list) => list.map((s) => (s.id === id ? { ...s, ...patch } : s)));
  const save = async () => {
    try {
      await change.mutateAsync({ runId, data: { steps: draft.map((s) => ({ id: s.id, enabled: s.enabled, label: s.label ?? "" })) } });
      await queryClient.invalidateQueries({ queryKey: getGetRunStepsQueryKey(runId) });
      toast.success("This period's steps are saved");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't save");
    }
  };
  return (
    <section className="flex flex-col gap-1.5 text-sm" aria-label="Steps for this period" data-testid="run-steps-editor">
      <h4 className="font-medium">Steps for this period</h4>
      <ol className="flex flex-col gap-1">
        {draft.map((step, at) => (
          <li key={step.id} className="flex flex-wrap items-center gap-2">
            <input type="checkbox" aria-label={`${step.plain_label} is on`} checked={step.enabled} disabled={!canEdit || step.done} onChange={(event) => edit(step.id, { enabled: event.target.checked })} />
            <Input className="h-7 w-56" aria-label={`Name of step ${at + 1}`} placeholder={step.plain_label} value={step.label ?? ""} disabled={!canEdit} onChange={(event) => edit(step.id, { label: event.target.value })} />
            <Button size="sm" aria-label={`Move ${step.plain_label} up`} disabled={!canEdit || step.done || at === 0 || draft[at - 1].done} onClick={() => move(at, -1)}><ArrowUp /></Button>
            <Button size="sm" aria-label={`Move ${step.plain_label} down`} disabled={!canEdit || step.done || at === draft.length - 1} onClick={() => move(at, 1)}><ArrowDown /></Button>
            {step.done ? <span className="text-xs text-fg-muted">done</span> : null}
          </li>
        ))}
      </ol>
      {canEdit ? (
        <div className="flex items-center gap-2">
          <Button size="sm" variant="primary" disabled={!dirty || change.isPending} onClick={save}>Save steps</Button>
          <span className="text-xs text-fg-muted">A step you switch off has its task closed, and comes back if you switch it on again.</span>
        </div>
      ) : null}
    </section>
  );
}
