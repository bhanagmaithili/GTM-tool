import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import type { ContentStep, ContentStepIn, TeamMember } from "@/shared/api/generated/model";
import { useListPrograms } from "@/shared/api/generated/tasks/tasks";
import { Button, Field, Input, Select } from "@/shared/ui";
import { AGENTS, inheritedChannelLabel, STEP_KINDS } from "./sequences";

type Row = ContentStepIn;
const toRows = (steps: ContentStep[]): Row[] => steps.map((s) => ({ kind: s.kind, label: s.label ?? null, user_id: s.user_id ?? null, offset_days: s.offset_days, agent: s.agent ?? null, channel: s.channel ?? null, approver_id: s.approver_id ?? null }));

/** The steps, in order: what, who (the sequence's owner when left empty) and how many days after the period starts. Saving a change to an approved sequence sends it back for approval. */
export function StepsEditor({ steps, team, canEdit, saving, onSave, program, channel }: { steps: ContentStep[]; team: TeamMember[] | undefined; canEdit: boolean; saving: boolean; onSave: (rows: Row[]) => void; program?: string | null; channel?: string | null }) {
  const channels = useListPrograms({ query: { staleTime: 60_000 } }).data?.find((p) => p.value === program)?.channels ?? [];
  const [rows, setRows] = useState<Row[]>(() => toRows(steps));
  const dirty = JSON.stringify(rows) !== JSON.stringify(toRows(steps));
  const set = (i: number, patch: Partial<Row>) => setRows((current) => current.map((row, j) => (j === i ? { ...row, ...patch } : row)));
  const move = (i: number, by: number) =>
    setRows((current) => {
      const next = current.slice();
      [next[i], next[i + by]] = [next[i + by], next[i]];
      return next;
    });
  return (
    <section aria-label="Steps" className="flex flex-col gap-3">
      <h3 className="text-sm font-medium">Steps</h3>
      {rows.length === 0 ? <p className="text-sm text-fg-muted">No steps yet. Add the first one.</p> : null}
      <ol className="flex flex-col gap-3">
        {rows.map((row, i) => (
          <li key={i} className="flex flex-col gap-2 rounded-lg border border-line p-3">
            <div className="grid gap-2 sm:grid-cols-2">
              <Field label={`Step ${i + 1}`}>
                <Select value={row.kind} disabled={!canEdit} onChange={(event) => set(i, { kind: event.target.value as Row["kind"], ...(event.target.value === "agent" ? {} : { agent: null }), ...(event.target.value === "approve" ? {} : { approver_id: null }) })}>
                  {STEP_KINDS.map((kind) => (
                    <option key={kind.value} value={kind.value}>
                      {kind.label}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Who">
                <Select value={row.user_id ?? ""} disabled={!canEdit} onChange={(event) => set(i, { user_id: event.target.value || null })}>
                  <option value="">The owner</option>
                  {team?.map((person) => (
                    <option key={person.id} value={person.id}>
                      {person.name}
                    </option>
                  ))}
                </Select>
              </Field>
              {row.kind === "agent" ? (
                <Field label="Who drafts it" className="sm:col-span-2" hint={row.agent ? "Starts once the theme is in, only while an admin has Agent drafting on. The draft goes to Review & send; nothing is posted or sent. If the agent can't, this becomes a task for the person above." : undefined}>
                  <Select value={row.agent ?? ""} disabled={!canEdit} onChange={(event) => set(i, { agent: (event.target.value || null) as Row["agent"] })}>
                    {AGENTS.map((agent) => (
                      <option key={agent.value} value={agent.value}>
                        {agent.label}
                      </option>
                    ))}
                  </Select>
                </Field>
              ) : null}
              {row.kind === "approve" ? (
                <Field label="Who approves it">
                  <Select value={row.approver_id ?? ""} disabled={!canEdit} onChange={(event) => set(i, { approver_id: event.target.value || null })}>
                    <option value="">The sequence's approver</option>
                    {team?.map((person) => (
                      <option key={person.id} value={person.id}>
                        {person.name}
                      </option>
                    ))}
                  </Select>
                </Field>
              ) : null}
              {channels.length > 0 ? (
                <Field label="Channel for this step" className="sm:col-span-2">
                  <Select value={row.channel ?? ""} disabled={!canEdit} onChange={(event) => set(i, { channel: event.target.value || null })}>
                    <option value="">{inheritedChannelLabel(channel)}</option>
                    {channels.map((channel) => (
                      <option key={channel} value={channel}>
                        {channel}
                      </option>
                    ))}
                  </Select>
                </Field>
              ) : (
                <Field label="Channel for this step" className="sm:col-span-2">
                  <Input value={row.channel ?? inheritedChannelLabel(channel)} readOnly className="bg-surface-raised" />
                </Field>
              )}
              <Field label={row.kind === "measure" ? "Days after it is posted" : "Days after the period starts"}>
                <Input type="number" min={0} max={365} value={row.offset_days ?? 0} readOnly={!canEdit} className={canEdit ? undefined : "bg-surface-raised"} onChange={(event) => set(i, { offset_days: Math.max(0, Number(event.target.value) || 0) })} />
              </Field>
              <Field label="Task title (optional)">
                <Input value={row.label ?? ""} readOnly={!canEdit} className={canEdit ? undefined : "bg-surface-raised"} onChange={(event) => set(i, { label: event.target.value || null })} />
              </Field>
            </div>
            {canEdit ? (
              <div className="flex gap-1">
                <Button size="sm" aria-label={`Move step ${i + 1} up`} disabled={i === 0} onClick={() => move(i, -1)}>
                  <ArrowUp />
                </Button>
                <Button size="sm" aria-label={`Move step ${i + 1} down`} disabled={i === rows.length - 1} onClick={() => move(i, 1)}>
                  <ArrowDown />
                </Button>
                <Button size="sm" aria-label={`Remove step ${i + 1}`} onClick={() => setRows((current) => current.filter((_, j) => j !== i))}>
                  <Trash2 />
                </Button>
              </div>
            ) : null}
          </li>
        ))}
      </ol>
      {canEdit ? (
        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={() => setRows((current) => [...current, { kind: "theme_request", offset_days: 0 }])}>
            <Plus /> Add a step
          </Button>
          <Button size="sm" variant="primary" disabled={!dirty} loading={saving} onClick={() => onSave(rows)}>
            Save steps
          </Button>
        </div>
      ) : null}
    </section>
  );
}
