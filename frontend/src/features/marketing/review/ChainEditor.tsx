import { useState } from "react";

import type { ContentApprovalSettingsChains, ContentApprovalSettingsRoleHolders, ChainStepIn, ChainStepInRole, TeamMember } from "@/shared/api/generated/model";
import { Button, Input, Select } from "@/shared/ui";
import { KINDS } from "./pieces";

type Step = { label: string; who: string; optional: boolean; stage: number };
export type SavedStep = ChainStepIn;
export type RoleHolders = Record<string, string | null>;

const ROLES = [
  { value: "account_owner", label: "The account owner" },
  { value: "author", label: "The piece's author" },
  { value: "byline", label: "The person the post is for" },
  { value: "product", label: "The product reviewer" },
  { value: "client", label: "The client step" },
  { value: "named_answerer", label: "The named answerer" },
] as const;
const HOLDER_ROLES = [...ROLES.filter((role) => role.value === "product" || role.value === "client" || role.value === "named_answerer"), { value: "website_owner", label: "The website owner (deploys in Framer)" }];
const ROLE = "role:";
const FACT_KINDS = [
  { value: "fact_new", label: "New approved fact" },
  { value: "fact_edit", label: "Change to an approved fact" },
  { value: "permission_change", label: "Change to a client permission" },
];

const toSteps = (chains: ContentApprovalSettingsChains, kind: string): Step[] =>
  (chains[kind] ?? []).map((step) => ({ label: step.label, who: step.role ? `${ROLE}${step.role}` : (step.approver?.id ?? ""), optional: step.optional, stage: step.stage ?? 1 }));

/** Admins: give a kind of piece several approval steps, in order, each a person or a role (resolved when the piece is sent for review), and name who holds the product and named-answerer roles. */
export function ChainEditor({ chains, holders, team, busy, onSave, onHolder }: { chains: ContentApprovalSettingsChains; holders: ContentApprovalSettingsRoleHolders; team: TeamMember[] | undefined; busy: boolean; onSave: (kind: string, steps: SavedStep[] | null) => Promise<void>; onHolder: (role: string, id: string | null) => Promise<void> }) {
  const first = KINDS.find((k) => (chains[k.value]?.length ?? 0) > 0)?.value ?? KINDS[0].value;
  const [kind, setKind] = useState<string>(first);
  const [steps, setSteps] = useState<Step[]>(() => toSteps(chains, first));
  const pick = (next: string) => {
    setKind(next);
    setSteps(toSteps(chains, next));
  };
  const change = (index: number, patch: Partial<Step>) => setSteps((all) => all.map((step, i) => (i === index ? { ...step, ...patch } : step)));
  const ready = steps.every((step) => step.label.trim() && step.who) && (steps.length > 0 || (chains[kind]?.length ?? 0) > 0);
  const save = () =>
    onSave(
      kind,
      steps.length === 0
        ? null
        : steps.map((step) => ({ label: step.label.trim(), approver_id: step.who.startsWith(ROLE) ? null : step.who, role: step.who.startsWith(ROLE) ? (step.who.slice(ROLE.length) as ChainStepInRole) : null, optional: step.optional, ...(kind === "video" ? { stage: step.stage } : {}) })),
    );
  const people = team?.map((person) => (
    <option key={person.id} value={person.id}>
      {person.name}
    </option>
  ));
  return (
    <div className="flex flex-col gap-2" aria-label="Approval steps">
      <p className="text-sm font-medium">Approval steps by kind</p>
      <p className="text-sm text-fg-muted">Add steps to send a kind of piece through more than one approver, in order. A step is a person or a role. An optional step is skipped when nobody holds its role. With no steps, a piece has one approval as before.</p>
      <Select aria-label="Kind of piece" value={kind} onChange={(event) => pick(event.target.value)}>
        {[...KINDS, ...FACT_KINDS].map((k) => (
          <option key={k.value} value={k.value}>
            {k.label}
            {(chains[k.value]?.length ?? 0) > 0 ? ` (${chains[k.value]?.length} ${chains[k.value]?.length === 1 ? "step" : "steps"})` : ""}
          </option>
        ))}
      </Select>
      {steps.map((step, index) => (
        <div key={index} className="flex flex-wrap items-center gap-2">
          <Input className="min-w-[11rem] flex-1" aria-label={`Step ${index + 1} name`} placeholder="Step name, such as Product check" maxLength={40} value={step.label} onChange={(event) => change(index, { label: event.target.value })} />
          <Select className="min-w-[13rem] flex-1" aria-label={`Step ${index + 1} approver`} value={step.who} onChange={(event) => change(index, { who: event.target.value })}>
            <option value="">Pick who</option>
            <optgroup label="Roles">
              {ROLES.map((role) => (
                <option key={role.value} value={`${ROLE}${role.value}`}>
                  {role.label}
                </option>
              ))}
            </optgroup>
            <optgroup label="People">{people}</optgroup>
          </Select>
          {kind === "video" && (
            <Select className="w-[9rem]" aria-label={`Step ${index + 1} stage`} value={String(step.stage)} onChange={(event) => change(index, { stage: Number(event.target.value) })}>
              <option value="1">Script (stage 1)</option>
              <option value="2">Final file (stage 2)</option>
            </Select>
          )}
          <label className="flex items-center gap-1.5 text-sm">
            <input type="checkbox" checked={step.optional} onChange={(event) => change(index, { optional: event.target.checked })} />
            Optional
          </label>
          <Button aria-label={`Remove step ${index + 1}`} onClick={() => setSteps((all) => all.filter((_, i) => i !== index))}>
            Remove
          </Button>
        </div>
      ))}
      <div className="flex flex-wrap gap-2">
        <Button disabled={busy || steps.length >= 5} onClick={() => setSteps((all) => [...all, { label: "", who: "", optional: false, stage: 1 }])}>
          Add a step
        </Button>
        <Button variant="primary" disabled={busy || !ready} onClick={() => void save()}>
          Save steps
        </Button>
      </div>
      <p className="mt-1 text-sm font-medium">Who holds each role</p>
      {HOLDER_ROLES.map((role) => (
        <label key={role.value} className="grid grid-cols-1 gap-1 text-sm sm:grid-cols-[minmax(0,10rem)_minmax(0,1fr)] sm:items-center sm:gap-2">
          <span className="break-words">{role.label}</span>
          <Select aria-label={`Person for ${role.label}`} value={holders[role.value]?.id ?? ""} disabled={busy} onChange={(event) => void onHolder(role.value, event.target.value || null)}>
            <option value="">Nobody named</option>
            {people}
          </Select>
        </label>
      ))}
    </div>
  );
}
