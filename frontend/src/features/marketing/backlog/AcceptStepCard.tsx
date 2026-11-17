import { useState } from "react";

import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { Button, Select, toast } from "@/shared/ui";
import { type AcceptStep, useSaveAcceptStep } from "./backlogApi";

const ROLES = [
  { value: "product", label: "Whoever holds Product" },
  { value: "client_step", label: "Whoever holds the Client step" },
  { value: "named_answerer", label: "Whoever holds the Named answerer" },
] as const;
const ROLE = "role:";

/** Admins: an optional step between the owner accepting an Agent suggestion and it becoming Accepted. Off by default; ideas people add never take it. */
export function AcceptStepCard({ step }: { step: AcceptStep }) {
  const save = useSaveAcceptStep();
  const { data: team } = useListTeamMembers({ query: { staleTime: 300_000 } });
  const [on, setOn] = useState(step.on);
  const [who, setWho] = useState(step.role ? `${ROLE}${step.role}` : (step.approver?.id ?? ""));
  const dirty = on !== step.on || who !== (step.role ? `${ROLE}${step.role}` : (step.approver?.id ?? ""));
  const submit = async () => {
    try {
      await save.mutateAsync({ on, approver_id: who && !who.startsWith(ROLE) ? who : null, role: who.startsWith(ROLE) ? who.slice(ROLE.length) : null });
      toast.success("Saved");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };
  return (
    <section className="flex flex-col gap-2 rounded-lg border border-line-subtle bg-surface p-4" aria-label="Approval step for suggestions">
      <p className="text-sm font-medium">Approval step for the agent's suggestions</p>
      <p className="text-sm text-fg-muted">When on, a channel owner accepting a suggestion sends it to this approver instead. Off, the owner alone accepts. Ideas people add themselves never take the step.</p>
      <div className="flex flex-wrap items-center gap-2">
        <Select aria-label="Approval step" className="w-28" value={on ? "on" : "off"} onChange={(event) => setOn(event.target.value === "on")}>
          <option value="off">Off</option>
          <option value="on">On</option>
        </Select>
        <Select aria-label="Who approves" className="min-w-[13rem] flex-1" value={who} onChange={(event) => setWho(event.target.value)}>
          <option value="">Who approves?</option>
          <optgroup label="People">
            {team?.map((person) => (
              <option key={person.id} value={person.id}>
                {person.name}
              </option>
            ))}
          </optgroup>
          <optgroup label="Roles">
            {ROLES.map((role) => (
              <option key={role.value} value={`${ROLE}${role.value}`}>
                {role.label}
              </option>
            ))}
          </optgroup>
        </Select>
        <Button size="sm" variant="primary" disabled={!dirty || (on && !who)} loading={save.isPending} onClick={() => void submit()}>
          Save
        </Button>
      </div>
    </section>
  );
}
