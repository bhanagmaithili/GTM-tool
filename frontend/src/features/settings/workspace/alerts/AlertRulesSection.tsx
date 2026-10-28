import { useQueryClient } from "@tanstack/react-query";
import { BellRing } from "lucide-react";
import { useRef } from "react";

import type { AlertRule, AlertRules } from "@/shared/api/generated/model";
import { getGetAlertRulesQueryKey, saveAlertRule, useGetAlertRules } from "@/shared/api/generated/alerts/alerts";
import { isApiError } from "@/shared/api/http";
import { formatRelative } from "@/shared/lib/format";
import { ErrorState, MultiSelect, Select, Skeleton, Switch, toast } from "@/shared/ui";
import type { SectionProps } from "@/features/settings/sectionProps";
import { NumberField } from "@/features/settings/ui/fields";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

type Saved = Pick<AlertRule, "enabled" | "settings">;
/** One change to a rule: switched on or off, or some of its settings. */
type Change = { enabled?: boolean; settings?: AlertRule["settings"] };

function RuleCard({ rule, people, editable, onSave }: { rule: AlertRule; people: AlertRules["people"]; editable: boolean; onSave: (rule: AlertRule, change: Change) => void }) {
  const set = (key: string, value: unknown) => onSave(rule, { settings: { [key]: value } });
  return (
    <SettingsCard
      title={rule.label}
      icon={<BellRing aria-hidden className="size-4 text-fg-muted" />}
      description={`${rule.description} Who hears: ${rule.who}`}
      status={<Switch checked={rule.enabled} disabled={!editable} label={rule.enabled ? "On" : "Off"} onChange={(enabled) => onSave(rule, { enabled })} />}
    >
      {rule.fields.map((field) => (
        <SettingRow key={field.key} label={field.label} description={field.hint ?? undefined}>
          {field.kind === "people" ? (
            <MultiSelect
              label={field.label}
              options={people.map((p) => ({ value: p.id, label: p.name }))}
              value={(rule.settings[field.key] as string[] | undefined) ?? []}
              onChange={(value) => editable && set(field.key, value)}
            />
          ) : field.kind === "weekday" ? (
            <Select aria-label={field.label} value={Number(rule.settings[field.key] ?? 0)} disabled={!editable} onChange={(e) => set(field.key, Number(e.target.value))} className="h-8 w-40">
              {WEEKDAYS.map((day, i) => (
                <option key={day} value={i}>
                  {day}
                </option>
              ))}
            </Select>
          ) : (
            <NumberField label={field.label} value={Number(rule.settings[field.key] ?? 0)} min={field.min ?? 0} max={field.max ?? 1000} unit={field.unit ?? undefined} disabled={!editable} onChange={(n) => set(field.key, n)} />
          )}
        </SettingRow>
      ))}
      {rule.updated_by && rule.updated_at ? <p className="px-4 pb-3 text-xs text-fg-subtle">Changed by {rule.updated_by.name} {formatRelative(rule.updated_at)}</p> : null}
    </SettingsCard>
  );
}

/** The alerts the CRM sends: each rule off until the Head of Sales turns it on, with who hears and when. */
export function AlertRulesSection({ canEdit }: SectionProps) {
  const queryClient = useQueryClient();
  const query = useGetAlertRules();
  // Each change saves at once. Per rule: what the next save starts from while earlier ones are still on their way (so a
  // quick second change can't put the first one back), and the saves themselves, one after another.
  const latest = useRef<Record<string, Saved>>({});
  const queue = useRef<Record<string, { last: Promise<void>; waiting: number }>>({});
  if (query.isLoading) return <Skeleton className="h-96" />;
  if (query.error || !query.data) return <ErrorState title="Alert rules didn't load" />;
  const view = query.data;
  const editable = canEdit && view.can_edit;
  const save = (rule: AlertRule, change: Change) => {
    const before = latest.current[rule.key] ?? { enabled: rule.enabled, settings: rule.settings };
    const next: Saved = { enabled: change.enabled ?? before.enabled, settings: { ...before.settings, ...change.settings } };
    if (JSON.stringify(next) === JSON.stringify(before)) return;
    latest.current[rule.key] = next;
    const line = (queue.current[rule.key] ??= { last: Promise.resolve(), waiting: 0 });
    line.waiting += 1;
    line.last = line.last.then(async () => {
      try {
        queryClient.setQueryData(getGetAlertRulesQueryKey(), await saveAlertRule(rule.key, next));
        if (change.enabled !== undefined) toast.success(change.enabled ? `"${rule.label}" is on` : `"${rule.label}" is off`);
      } catch (problem) {
        toast.error(isApiError(problem) ? problem.message : "Couldn't save the rule");
      } finally {
        // Once nothing is waiting, the next change starts from the server's copy again.
        line.waiting -= 1;
        if (!line.waiting) delete latest.current[rule.key];
      }
    });
  };
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-fg-muted">
        Alerts land in each person&apos;s inbox (the bell) and on their phone. Rules start off, except replies. Each says the same thing once; the checks run every hour, and a reply alerts within minutes.
        {editable ? "" : " Only admins and the Head of Sales change these."}
      </p>
      {view.rules.map((rule) => (
        <RuleCard key={rule.key} rule={rule} people={view.people} editable={editable} onSave={(r, c) => void save(r, c)} />
      ))}
    </div>
  );
}
