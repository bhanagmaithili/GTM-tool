import { useQueryClient } from "@tanstack/react-query";

import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { Select } from "@/shared/ui";

export type Option = { value: string; label: string; disabled?: boolean };

/** A select that always shows what is stored: a value that is no longer on the list stays visible, disabled, never a blank. */
export function Choice({ value, options, onChange, label, none }: { value: string; options: Option[]; onChange: (v: string) => void; label: string; none?: string }) {
  const all = [...(none ? [{ value: "", label: none }] : []), ...options];
  if (value && !all.some((o) => o.value === value)) all.push({ value, label: value, disabled: true });
  return (
    <Select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      {all.map((o) => <option key={o.value} value={o.value} disabled={o.disabled}>{o.label}</option>)}
    </Select>
  );
}

export function PersonChoice({ value, onChange, label, none = "No one" }: { value: string; onChange: (v: string) => void; label: string; none?: string }) {
  const team = useListTeamMembers({ query: { staleTime: 5 * 60_000 } }).data ?? [];
  return <Choice value={value} label={label} none={none} onChange={onChange} options={team.map((p) => ({ value: p.id, label: p.name }))} />;
}

/** After any write, every Control panel read is fetched again so the page shows what the server now holds. */
export function useRefreshPlan() {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ predicate: (q) => String(q.queryKey[0]).includes("/marketing/control") });
}

export const problem = (error: unknown, fallback: string) => (isApiError(error) ? error.message : fallback);

/** An ISO date from a due timestamp (for a date input), and back as the end of that day's morning in UTC. */
export const dayOf = (iso?: string | null) => (iso ? iso.slice(0, 10) : "");
export const dueOf = (day: string) => (day ? `${day}T09:00:00Z` : null);

/** Roles an owner or approver can be instead of a person (resolved per item, or left on the admin queue). */
export const ROLE_OPTIONS = [
  { value: "account_owner", label: "Account owner" }, { value: "product", label: "Product" }, { value: "client_step", label: "Client step" }, { value: "named_answerer", label: "Named answerer" },
  { value: "demo_team", label: "Demo team" }, { value: "to_assign", label: "To assign" }, { value: "host_to_name", label: "Host to name" }, { value: "marketing_agent", label: "Marketing agent" },
];
