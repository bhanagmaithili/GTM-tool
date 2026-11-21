import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";

import type { PersonRef, WorkflowStep } from "@/shared/api/generated/model";
import { Button, Input, Select, Switch } from "@/shared/ui";

const KINDS = [["", "Not set"], ["agent", "Agent step"], ["person", "Person step"], ["approval", "Approval (checker)"], ["outside", "Outside party (customer or vendor)"]];
const ROUNDS = [["", "Not set"], ["unlimited", "Unlimited"], ["2", "2"], ["3", "3"]];

/** The channel's step list, as a template: reorder, switch off, rename, add your own, and say where a send-back goes. Nothing here runs anything. */
export function StepsEditor({ steps, onChange, people, readOnly }: { steps: WorkflowStep[]; onChange: (s: WorkflowStep[]) => void; people: PersonRef[]; readOnly?: boolean }) {
  const set = (i: number, patch: Partial<WorkflowStep>) => onChange(steps.map((s, n) => (n === i ? { ...s, ...patch } : s)));
  const move = (i: number, by: number) => {
    const next = [...steps];
    const [item] = next.splice(i, 1);
    next.splice(i + by, 0, item);
    onChange(next.map((s) => ({ ...s, send_back_to: undefined })));  // a send-back points at a position, so moving steps clears them: set them again
  };
  return (
    <ol className="flex flex-col gap-2" aria-label="Workflow steps">
      {steps.map((s, i) => (
        <li key={`${i}-${s.name}`} className="rounded-md border border-line-subtle p-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="w-5 text-xs text-fg-muted">{i + 1}.</span>
            <Input aria-label={`Step ${i + 1} name`} className="max-w-56" value={s.name} disabled={readOnly} onChange={(e) => set(i, { name: e.target.value })} />
            <Switch label={`Use step ${i + 1}`} checked={s.on !== false} disabled={readOnly} onChange={(on) => set(i, { on })} />
            <span className="text-xs text-fg-muted">{s.on === false ? "Off" : "On"}</span>
            {readOnly ? null : (
              <span className="ml-auto flex gap-1">
                <Button variant="ghost" size="sm" aria-label={`Move step ${i + 1} up`} disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp className="size-3.5" /></Button>
                <Button variant="ghost" size="sm" aria-label={`Move step ${i + 1} down`} disabled={i === steps.length - 1} onClick={() => move(i, 1)}><ArrowDown className="size-3.5" /></Button>
                <Button variant="ghost" size="sm" aria-label={`Remove step ${i + 1}`} onClick={() => onChange(steps.filter((_, n) => n !== i))}><Trash2 className="size-3.5" /></Button>
              </span>
            )}
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2 pl-7 text-xs text-fg-muted">
            <Select aria-label={`Step ${i + 1} kind`} value={s.kind ?? ""} disabled={readOnly} onChange={(e) => set(i, { kind: e.target.value || undefined })}>{KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>
            <Select aria-label={`Step ${i + 1} person`} value={s.person ?? ""} disabled={readOnly} onChange={(e) => set(i, { person: e.target.value || undefined })}><option value="">Person not chosen</option>{people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select>
            {s.kind === "approval" ? (
              <>
                <Select aria-label={`Step ${i + 1} send back to`} value={s.send_back_to ? String(s.send_back_to) : ""} disabled={readOnly || i === 0} onChange={(e) => set(i, { send_back_to: e.target.value ? Number(e.target.value) : undefined })}>
                  <option value="">If sent back: not set</option>
                  {steps.slice(0, i).map((x, n) => <option key={n} value={n + 1}>Back to {n + 1}. {x.name}</option>)}
                </Select>
                <Select aria-label={`Step ${i + 1} rounds`} value={s.rounds ?? ""} disabled={readOnly} onChange={(e) => set(i, { rounds: e.target.value || undefined })}>{ROUNDS.map(([v, l]) => <option key={v} value={v}>{v ? `Rounds: ${l}` : "Rounds: not set"}</option>)}</Select>
                <label className="flex items-center gap-1.5"><input type="checkbox" disabled={readOnly} checked={s.comment_required === true} onChange={(e) => set(i, { comment_required: e.target.checked })} />Comment required</label>
              </>
            ) : null}
          </div>
        </li>
      ))}
      {readOnly ? null : <Button size="sm" className="self-start" onClick={() => onChange([...steps, { name: "Custom step", on: true, kind: "person" }])}><Plus className="size-3.5" /> Add a step</Button>}
    </ol>
  );
}
