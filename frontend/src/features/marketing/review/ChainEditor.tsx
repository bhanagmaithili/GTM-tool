import { useState } from "react";

import type { ContentApprovalSettingsChains, TeamMember } from "@/shared/api/generated/model";
import { Button, Input, Select } from "@/shared/ui";
import { KINDS } from "./pieces";

type Step = { label: string; who: string };
type Saved = { label: string; approver_id: string | null; account_owner: boolean };
const OWNER = "__account_owner__";

const toSteps = (chains: ContentApprovalSettingsChains, kind: string): Step[] =>
  (chains[kind] ?? []).map((step) => ({ label: step.label, who: step.account_owner ? OWNER : (step.approver?.id ?? "") }));

/** Admins: give a kind of piece several approval steps, in order, each a person or the account's owner. A kind with no steps keeps one approval. */
export function ChainEditor({ chains, team, busy, onSave }: { chains: ContentApprovalSettingsChains; team: TeamMember[] | undefined; busy: boolean; onSave: (kind: string, steps: Saved[] | null) => Promise<void> }) {
  const first = KINDS.find((k) => (chains[k.value]?.length ?? 0) > 0)?.value ?? KINDS[0].value;
  const [kind, setKind] = useState<string>(first);
  const [steps, setSteps] = useState<Step[]>(() => toSteps(chains, first));
  const pick = (next: string) => {
    setKind(next);
    setSteps(toSteps(chains, next));
  };
  const change = (index: number, patch: Partial<Step>) => setSteps((all) => all.map((step, i) => (i === index ? { ...step, ...patch } : step)));
  const ready = steps.every((step) => step.label.trim() && step.who) && (steps.length > 0 || (chains[kind]?.length ?? 0) > 0);
  const save = () => onSave(kind, steps.length === 0 ? null : steps.map((step) => ({ label: step.label.trim(), approver_id: step.who === OWNER ? null : step.who, account_owner: step.who === OWNER })));
  return (
    <div className="flex flex-col gap-2" aria-label="Approval steps">
      <p className="text-sm font-medium">Approval steps by kind</p>
      <p className="text-sm text-fg-muted">Add steps to send a kind of piece through more than one approver, in order. With none, it has one approval as before.</p>
      <Select aria-label="Kind of piece" value={kind} onChange={(event) => pick(event.target.value)}>
        {KINDS.map((k) => (
          <option key={k.value} value={k.value}>
            {k.label}
            {(chains[k.value]?.length ?? 0) > 0 ? ` (${chains[k.value]?.length} steps)` : ""}
          </option>
        ))}
      </Select>
      {steps.map((step, index) => (
        <div key={index} className="grid grid-cols-1 gap-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]">
          <Input aria-label={`Step ${index + 1} name`} placeholder="Step name, such as Product check" maxLength={40} value={step.label} onChange={(event) => change(index, { label: event.target.value })} />
          <Select aria-label={`Step ${index + 1} approver`} value={step.who} onChange={(event) => change(index, { who: event.target.value })}>
            <option value="">Pick who</option>
            <option value={OWNER}>The account owner</option>
            {team?.map((person) => (
              <option key={person.id} value={person.id}>
                {person.name}
              </option>
            ))}
          </Select>
          <Button aria-label={`Remove step ${index + 1}`} onClick={() => setSteps((all) => all.filter((_, i) => i !== index))}>
            Remove
          </Button>
        </div>
      ))}
      <div className="flex flex-wrap gap-2">
        <Button disabled={busy || steps.length >= 5} onClick={() => setSteps((all) => [...all, { label: "", who: "" }])}>
          Add a step
        </Button>
        <Button variant="primary" disabled={busy || !ready} onClick={() => void save()}>
          Save steps
        </Button>
      </div>
    </div>
  );
}
