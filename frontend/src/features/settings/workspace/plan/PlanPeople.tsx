import { useQueryClient } from "@tanstack/react-query";
import { Users } from "lucide-react";

import type { PlanPerson, PlanView } from "@/shared/api/generated/model";
import { getGetPlanQueryKey, updatePeople } from "@/shared/api/generated/plan/plan";
import { isApiError } from "@/shared/api/http";
import { humanize } from "@/shared/lib/format";
import { Input, Select, toast } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

/** Who the plan measures, as an SDR or an AE, and when each new hire's ramp started. Each change saves on its own. */
export function PlanPeople({ people, canEdit }: { people: PlanPerson[]; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const save = async (person: PlanPerson, change: Partial<Pick<PlanPerson, "plan_role" | "starts_on">>) => {
    const next = { plan_role: person.plan_role ?? null, starts_on: person.starts_on ?? null, ...change };
    try {
      const view: PlanView = await updatePeople([{ user_id: person.user.id, plan_role: next.plan_role, starts_on: next.plan_role ? next.starts_on : null }]);
      queryClient.setQueryData(getGetPlanQueryKey(), view);
      await queryClient.invalidateQueries({ queryKey: ["/api/v2/plan/team"] });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save that change");
    }
  };
  const rows = [...people].sort((a, b) => Number(Boolean(b.plan_role)) - Number(Boolean(a.plan_role)) || a.user.name.localeCompare(b.user.name));
  return (
    <SettingsCard
      title="Who the plan covers"
      icon={<Users aria-hidden className="size-4 text-fg-muted" />}
      description="SDRs are measured on points, AEs on first-year ACV. Set a ramp start for anyone new; leave it empty for someone past ramp."
    >
      <ul className="flex flex-col divide-y divide-line-subtle px-4">
        {rows.map((person) => (
          <li key={person.user.id} className="flex flex-wrap items-center gap-x-3 gap-y-1.5 py-2 text-sm">
            <div className="min-w-0 flex-1 basis-40">
              <p className="truncate text-fg">{person.user.name}</p>
              <p className="text-xs text-fg-muted">{humanize(person.role)}</p>
            </div>
            <Select
              aria-label={`How the plan measures ${person.user.name}`}
              value={person.plan_role ?? ""}
              disabled={!canEdit}
              onChange={(e) => void save(person, { plan_role: (e.target.value || null) as PlanPerson["plan_role"] })}
              className="h-8 w-36"
            >
              <option value="">Not on the plan</option>
              <option value="sdr">SDR</option>
              <option value="ae">AE</option>
            </Select>
            <Input
              type="date"
              aria-label={`${person.user.name}'s ramp start`}
              value={person.starts_on ?? ""}
              disabled={!canEdit || !person.plan_role}
              onChange={(e) => void save(person, { starts_on: e.target.value || null })}
              className="h-8 w-40"
            />
          </li>
        ))}
      </ul>
    </SettingsCard>
  );
}
