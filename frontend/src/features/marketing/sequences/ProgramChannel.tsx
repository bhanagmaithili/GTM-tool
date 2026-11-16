import { useListPrograms } from "@/shared/api/generated/tasks/tasks";
import { Field, Input, Select } from "@/shared/ui";

/** The Marketing program a sequence belongs to and one of that program's channels. Until an admin has set the programs up in Settings, the channel is plain text, as before. */
export function ProgramChannel({ program, channel, onChange }: { program: string; channel: string; onChange: (next: { program: string; channel: string }) => void }) {
  const programs = useListPrograms({ query: { staleTime: 60_000 } }).data ?? [];
  if (programs.length === 0) {
    return (
      <Field label="Channel (optional)">
        <Input value={channel} onChange={(event) => onChange({ program, channel: event.target.value })} placeholder="LinkedIn company page" />
      </Field>
    );
  }
  const channels = programs.find((p) => p.value === program)?.channels ?? [];
  return (
    <>
      <Field label="Program (optional)">
        <Select value={program} onChange={(event) => onChange({ program: event.target.value, channel: "" })}>
          <option value="">No program</option>
          {programs.map((p) => (
            <option key={p.value} value={p.value}>
              {p.label}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Channel (optional)">
        <Select value={channel} disabled={!program || channels.length === 0} onChange={(event) => onChange({ program, channel: event.target.value })}>
          <option value="">{program ? "No channel" : "Pick a program first"}</option>
          {channels.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </Select>
      </Field>
    </>
  );
}
