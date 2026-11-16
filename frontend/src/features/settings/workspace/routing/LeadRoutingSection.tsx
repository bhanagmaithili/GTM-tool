import { useQueryClient } from "@tanstack/react-query";
import { Clock, Route, UserCheck } from "lucide-react";
import { useState } from "react";

import { getGetLeadRoutingSettingsQueryKey, saveLeadRoutingSettings, useGetLeadRoutingSettings } from "@/shared/api/generated/intake/intake";
import type { RoutingSettings, RoutingView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { ErrorState, Input, Skeleton, Switch, Tag, toast } from "@/shared/ui";
import type { SectionProps } from "@/features/settings/sectionProps";
import { NumberField } from "@/features/settings/ui/fields";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { useDraft } from "@/features/settings/useDraft";
import { HoursFields } from "./HoursFields";
import { LeadAutomationCard } from "./LeadAutomationCard";
import { LeadSequenceRulesCard } from "./LeadSequenceRulesCard";
import { RoutingMembers } from "./RoutingMembers";

const settingsOf = (view: RoutingView): RoutingSettings => ({
  approver_ids: view.approver_ids,
  members: view.members,
  default_hours: view.default_hours,
  us_countries: view.us_countries,
  pickup_hours: view.pickup_hours,
  escalate_hours: view.escalate_hours,
  pickup_rule_on: view.pickup_rule_on,
});

/** Who approves inbound leads, who gets each one, and how fast they must reach out. The sales head's settings. */
export function LeadRoutingSection({ canEdit }: SectionProps) {
  const queryClient = useQueryClient();
  const query = useGetLeadRoutingSettings();
  const view = query.data;
  const draft = useDraft<RoutingSettings>(view ? settingsOf(view) : undefined);
  const [saving, setSaving] = useState(false);
  const [countries, setCountries] = useState<string | null>(null);
  if (query.isLoading) return <Skeleton className="h-96" />;
  if (query.error || !view || !draft.draft) return <ErrorState title="Lead routing didn't load" />;
  const d = draft.draft;
  const people = view.people;
  const notAdmins = d.approver_ids.map((id) => people.find((p) => p.id === id)).filter((p) => p && !p.is_admin);

  const save = async () => {
    setSaving(true);
    try {
      const saved = await saveLeadRoutingSettings({
        ...d,
        us_countries:
          countries === null
            ? d.us_countries
            : countries
                .split(",")
                .map((c) => c.trim())
                .filter(Boolean),
      });
      queryClient.setQueryData(getGetLeadRoutingSettingsQueryKey(), saved);
      draft.commit(settingsOf(saved));
      setCountries(null);
      toast.success("Lead routing saved");
    } catch (problem) {
      toast.error(isApiError(problem) ? problem.message : "Couldn't save");
    } finally {
      setSaving(false);
    }
  };
  const bar = {
    dirty: draft.dirty || countries !== null,
    saving,
    onSave: () => void save(),
    onDiscard: () => {
      draft.discard();
      setCountries(null);
    },
    label: "Save lead routing",
  };
  const readOnly = canEdit ? undefined : "Only admins and whoever manages the team (the sales head) change lead routing.";

  return (
    <div className="flex flex-col gap-4">
      <SettingsCard
        title="Who approves leads"
        icon={<UserCheck aria-hidden className="size-4 text-fg-muted" />}
        description="They accept or reject leads in the lead inbox, and so can admins and anyone given Approve inbound leads in Roles & permissions. With the waiting-lead alert on (Settings → Alerts), they're told when a lead waits; with nobody named here, whoever has that permission is told."
        save={canEdit ? bar : undefined}
        readOnlyNote={readOnly}
      >
        <div className="flex flex-col gap-2 px-4 py-3">
          <div className="flex flex-wrap gap-1.5">
            {people
              .filter((p) => p.is_active)
              .map((person) => {
                const on = d.approver_ids.includes(person.id);
                return (
                  <button
                    key={person.id}
                    type="button"
                    disabled={!canEdit}
                    aria-pressed={on}
                    onClick={() => draft.patch({ approver_ids: on ? d.approver_ids.filter((id) => id !== person.id) : [...d.approver_ids, person.id] })}
                    className={
                      on
                        ? "rounded-full border border-accent bg-accent-soft px-2.5 py-1 text-xs text-fg"
                        : "rounded-full border border-line px-2.5 py-1 text-xs text-fg-muted hover:text-fg"
                    }
                  >
                    {person.name}
                  </button>
                );
              })}
          </div>
          {notAdmins.length ? (
            <p className="text-xs text-fg-muted">
              {notAdmins.map((p) => p?.name).join(", ")} can accept and reject leads. Adding a lead to a marketing account and setting its owner still need an admin role, so make
              them an admin in Team if they'll do both.
            </p>
          ) : null}
        </div>
      </SettingsCard>

      <SettingsCard
        title="Who gets each lead"
        icon={<Route aria-hidden className="size-4 text-fg-muted" />}
        description="If someone already works the lead's account, they get it. Otherwise it goes to the next rep in turn who covers where the account is based (its country, not the contact's)."
        save={canEdit ? bar : undefined}
        readOnlyNote={readOnly}
      >
        <SettingRow label="Countries that count as US" description="Separate with commas. Every other country counts as outside the US." stacked>
          <Input
            value={countries ?? d.us_countries.join(", ")}
            disabled={!canEdit}
            onChange={(event) => setCountries(event.target.value)}
            aria-label="Countries that count as US"
          />
        </SettingRow>
        <div className="px-4 pb-4">
          <RoutingMembers
            members={d.members}
            people={people}
            teamHours={d.default_hours}
            nextUp={view.next_up}
            disabled={!canEdit}
            onChange={(members) => draft.patch({ members })}
          />
        </div>
      </SettingsCard>

      <SettingsCard
        title="Pickup rule"
        icon={<Clock aria-hidden className="size-4 text-fg-muted" />}
        status={d.pickup_rule_on ? <Tag color="green">On</Tag> : <Tag>Off: the 24-hour reminder runs</Tag>}
        description="Picked up means the rep's own first call, email, LinkedIn or WhatsApp message to the lead; notes and status changes don't count. The clock runs only in the rep's working hours."
        save={canEdit ? bar : undefined}
        readOnlyNote={readOnly}
      >
        <SettingRow label="Use this rule" description="While it's off, a lead nobody has touched 24 hours after it's assigned sends one reminder to a fixed list instead, whatever the rep's hours.">
          <Switch checked={d.pickup_rule_on} disabled={!canEdit} onChange={(on) => draft.patch({ pickup_rule_on: on })} label="Use the pickup rule" />
        </SettingRow>
        <SettingRow label="Time to reach out" description="Working hours after the lead is assigned. Then the rep gets a reminder.">
          <NumberField
            label="Working hours to reach out"
            value={d.pickup_hours}
            min={0.5}
            max={48}
            step={0.5}
            unit="working hours"
            disabled={!canEdit}
            onChange={(pickup_hours) => draft.patch({ pickup_hours })}
          />
        </SettingRow>
        <SettingRow label="Then tell the approvers" description="Working hours after the rep's reminder, if there's still no outreach. With nobody named above, the fixed list is told.">
          <NumberField
            label="Working hours before approvers hear"
            value={d.escalate_hours}
            min={0}
            max={48}
            step={0.5}
            unit="working hours"
            disabled={!canEdit}
            onChange={(escalate_hours) => draft.patch({ escalate_hours })}
          />
        </SettingRow>
        <SettingRow label="Team working hours" description="For anyone without their own hours above." stacked>
          <HoursFields label="Team" value={d.default_hours} disabled={!canEdit} onChange={(default_hours) => draft.patch({ default_hours })} />
        </SettingRow>
      </SettingsCard>
      <LeadAutomationCard />
      <LeadSequenceRulesCard />
      {view.updated_by ? <p className="px-1 text-xs text-fg-subtle">Last changed by {view.updated_by.name}.</p> : null}
    </div>
  );
}
