import { ArrowDown, ArrowUp, Plus, X } from "lucide-react";

import type { RoutingMember, RoutingPerson, WorkingHours } from "@/shared/api/generated/model";
import { Button, Select, Switch, Tag } from "@/shared/ui";
import { HoursFields } from "./HoursFields";

const COVERS: { value: RoutingMember["covers"]; label: string }[] = [
  { value: "all", label: "All accounts" },
  { value: "us", label: "US accounts only" },
  { value: "outside_us", label: "Accounts outside the US" },
];

interface Props {
  members: RoutingMember[];
  people: RoutingPerson[];
  teamHours: WorkingHours;
  nextUp: Record<string, string | null | undefined>;
  disabled: boolean;
  onChange: (members: RoutingMember[]) => void;
}

function move(list: RoutingMember[], from: number, to: number): RoutingMember[] {
  const next = [...list];
  const [item] = next.splice(from, 1);
  next.splice(to, 0, item);
  return next;
}

/** The reps leads can go to, in rotation order: who takes turns, which accounts they cover, and their hours. */
export function RoutingMembers({ members, people, teamHours, nextUp, disabled, onChange }: Props) {
  const byId = new Map(people.map((person) => [person.id, person]));
  const listed = new Set(members.map((member) => member.user_id));
  const addable = people.filter((person) => person.is_active && !listed.has(person.id) && ["sdr", "ae"].includes(person.role));
  const patch = (index: number, change: Partial<RoutingMember>) => onChange(members.map((member, i) => (i === index ? { ...member, ...change } : member)));

  return (
    <div className="flex flex-col gap-2">
      {members.length ? (
        <ul className="divide-y divide-line-subtle rounded-lg border border-line">
          {members.map((member, index) => {
            const person = byId.get(member.user_id);
            const next = [nextUp.us === member.user_id ? "US" : null, nextUp.outside_us === member.user_id ? "outside the US" : null].filter(Boolean);
            return (
              <li key={member.user_id} className="flex flex-col gap-2 px-3 py-2.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium text-fg">{person?.name ?? "Someone who left"}</span>
                  {person ? <span className="text-xs text-fg-muted uppercase">{person.role}</span> : null}
                  {person && !person.is_active ? <Tag color="red">Deactivated</Tag> : null}
                  {next.length && member.rotation ? <Tag color="green">Next up for {next.join(" and ")}</Tag> : null}
                  <div className="ml-auto flex items-center gap-0.5">
                    <Button size="icon" variant="ghost" aria-label="Move up" disabled={disabled || !index} onClick={() => onChange(move(members, index, index - 1))}>
                      <ArrowUp />
                    </Button>
                    <Button
                      size="icon"
                      variant="ghost"
                      aria-label="Move down"
                      disabled={disabled || index === members.length - 1}
                      onClick={() => onChange(move(members, index, index + 1))}
                    >
                      <ArrowDown />
                    </Button>
                    <Button
                      size="icon"
                      variant="ghost"
                      aria-label={`Remove ${person?.name ?? "rep"}`}
                      disabled={disabled}
                      onClick={() => onChange(members.filter((_, i) => i !== index))}
                    >
                      <X />
                    </Button>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-3 text-sm">
                  <label className="inline-flex items-center gap-2 text-fg">
                    <Switch checked={member.rotation ?? true} disabled={disabled} onChange={(rotation) => patch(index, { rotation })} label="Takes turns for fresh leads" />
                    Takes turns
                  </label>
                  <Select
                    value={member.covers ?? "all"}
                    disabled={disabled}
                    aria-label="Which accounts"
                    className="w-56"
                    onChange={(event) => patch(index, { covers: event.target.value as RoutingMember["covers"] })}
                  >
                    {COVERS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </Select>
                  <label className="inline-flex items-center gap-2 text-fg-muted">
                    <Switch
                      checked={Boolean(member.hours)}
                      disabled={disabled}
                      onChange={(own) => patch(index, { hours: own ? { ...teamHours } : null })}
                      label="Own working hours"
                    />
                    Own hours
                  </label>
                </div>
                {member.hours ? (
                  <HoursFields label={`${person?.name ?? "Rep"} hours`} value={member.hours} disabled={disabled} onChange={(hours) => patch(index, { hours })} />
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="text-sm text-fg-muted">Nobody yet. Add the SDRs who take inbound leads, in the order they take turns.</p>
      )}
      {addable.length && !disabled ? (
        <div className="flex items-center gap-2">
          <Select
            value=""
            aria-label="Add a rep"
            className="w-64"
            onChange={(event) => event.target.value && onChange([...members, { user_id: event.target.value, rotation: true, covers: "all", hours: null }])}
          >
            <option value="">Add a rep…</option>
            {addable.map((person) => (
              <option key={person.id} value={person.id}>
                {person.name} ({person.role.toUpperCase()})
              </option>
            ))}
          </Select>
          <Plus className="size-4 text-fg-subtle" aria-hidden />
        </div>
      ) : null}
    </div>
  );
}
