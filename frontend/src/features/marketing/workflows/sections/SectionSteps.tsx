import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";

import type { PersonRef, TemplateStep, WorkflowChannelDetail } from "@/shared/api/generated/model";
import { Button, Input, Select, Skeleton, toast } from "@/shared/ui";
import { problem, useChannelTemplate } from "./useChannelTemplate";

const label = (s: TemplateStep, options: { value: string; label: string }[]) => s.label || options.find((o) => o.value === s.kind)?.label || s.kind;

/** Workflow steps of the channel's template: kind, label, person, days after the period starts, approver (approve steps) and Studio agent (agent steps). Saves with the rest of the template. Starts nothing. */
export function SectionSteps({ data, readOnly }: { data: WorkflowChannelDetail; readOnly: boolean }) {
  const { view, query, save, saving } = useChannelTemplate(data.channel.id);
  const [steps, setSteps] = useState<TemplateStep[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setSteps(null); }, [view]);
  if (query.isPending) return <Skeleton className="h-40 w-full" />;
  if (query.isError || !view) return <p role="alert" className="text-sm text-danger">{problem(query.error)}</p>;
  const locked = readOnly || !view.editable;
  const list = steps ?? view.template.steps ?? [];
  const people: PersonRef[] = data.people;
  const kinds = view.options.step_kinds;
  const agents = view.options.studio_agents;
  const set = (i: number, patch: Partial<TemplateStep>) => setSteps(list.map((s, n) => (n === i ? { ...s, ...patch } : s)));
  const move = (i: number, by: number) => { const next = [...list]; const [item] = next.splice(i, 1); next.splice(i + by, 0, item); setSteps(next); };
  const onKind = (i: number, kind: TemplateStep["kind"]) => set(i, { kind, ...(kind !== "approve" ? { approver_id: null } : {}), ...(kind !== "agent" ? { studio_agent: null } : {}) });
  const reset = () => setSteps(view.defaults.steps ?? []);
  const onSave = () => { setError(null); save({ steps: list }, { onSuccess: () => toast.success("Steps saved. Nothing was started."), onError: setError }); };
  return (
    <section className="flex flex-col gap-3" aria-label="Workflow steps">
      <p className="text-xs text-fg-muted">{view.saved ? "These are this channel's own steps." : "These are the type's default steps. Saving makes them this channel's own."} Each new piece gets its own copy; days count from the start of its slot.</p>
      {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
      <ol className="flex flex-col gap-2" aria-label="Template steps">
        {list.map((s, i) => (
          <li key={i} className="rounded-md border border-line-subtle bg-surface p-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="w-5 text-xs text-fg-muted">{i + 1}.</span>
              <Select aria-label={`Step ${i + 1} kind`} className="w-44" value={s.kind} disabled={locked} onChange={(e) => onKind(i, e.target.value as TemplateStep["kind"])}>{kinds.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}</Select>
              <Input aria-label={`Step ${i + 1} label`} className="max-w-56" placeholder={label({ ...s, label: null }, kinds)} value={s.label ?? ""} disabled={locked} onChange={(e) => set(i, { label: e.target.value || null })} />
              {locked ? null : (
                <span className="ml-auto flex gap-1">
                  <Button variant="ghost" size="sm" aria-label={`Move step ${i + 1} up`} disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp className="size-3.5" /></Button>
                  <Button variant="ghost" size="sm" aria-label={`Move step ${i + 1} down`} disabled={i === list.length - 1} onClick={() => move(i, 1)}><ArrowDown className="size-3.5" /></Button>
                  <Button variant="ghost" size="sm" aria-label={`Remove step ${i + 1}`} onClick={() => setSteps(list.filter((_, n) => n !== i))}><Trash2 className="size-3.5" /></Button>
                </span>
              )}
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2 pl-7 text-xs text-fg-muted">
              <Select aria-label={`Step ${i + 1} person`} className="w-56" value={s.person_id ?? ""} disabled={locked} onChange={(e) => set(i, { person_id: e.target.value || null })}><option value="">Person: owner</option>{people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select>
              <label className="flex items-center gap-1.5">Day <Input aria-label={`Step ${i + 1} days after the period starts`} type="number" min={0} max={365} className="w-20" value={s.offset_days ?? 0} disabled={locked} onChange={(e) => set(i, { offset_days: Math.min(365, Math.max(0, Number(e.target.value) || 0)) })} /></label>
              {s.kind === "approve" ? <Select aria-label={`Step ${i + 1} approver`} className="w-60" value={s.approver_id ?? ""} disabled={locked} onChange={(e) => set(i, { approver_id: e.target.value || null })}><option value="">Approver: the channel's</option>{people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select> : null}
              {s.kind === "agent" ? <Select aria-label={`Step ${i + 1} Studio agent`} className="w-60" value={s.studio_agent ?? ""} disabled={locked} onChange={(e) => set(i, { studio_agent: e.target.value || null })}><option value="">Agent: the existing one</option>{agents.map((a) => <option key={a.value} value={a.value}>{a.label}</option>)}</Select> : null}
            </div>
          </li>
        ))}
      </ol>
      {locked ? <p className="text-xs text-fg-muted">{view.editable ? "Only marketing admins change the steps." : "Phase 2/3: this type's steps are shown read-only."}</p> : (
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" size="sm" disabled={list.length >= 20} onClick={() => setSteps([...list, { kind: "agent", offset_days: 0 }])}><Plus className="size-3.5" /> Add a step</Button>
          <Button variant="ghost" size="sm" onClick={reset}>Use the type's default steps</Button>
          <span className="ml-auto self-center text-xs text-fg-muted">Save steps saves this section only.</span>
          <Button variant="primary" size="sm" disabled={steps === null || list.length === 0} loading={saving} onClick={onSave}>Save steps</Button>
        </div>
      )}
    </section>
  );
}
