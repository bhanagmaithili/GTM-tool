import { useQueryClient } from "@tanstack/react-query";
import { Inbox, PenLine, Send } from "lucide-react";
import { useState } from "react";

import type { OutreachSettingsView } from "@/shared/api/generated/model";
import { getGetOutreachSettingsQueryKey, saveOutreachSettings, useGetOutreachSettings } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { ErrorState, Input, MultiSelect, Select, Skeleton, Switch, toast } from "@/shared/ui";
import type { SectionProps } from "@/features/settings/sectionProps";
import { NumberField } from "@/features/settings/ui/fields";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { useDraft } from "@/features/settings/useDraft";
import { CARD_FIELDS, changedFields, type Field } from "./outreachFields";
import { ReplyToneCard } from "./ReplyToneCard";
import { WritingRulesCard } from "./WritingRulesCard";

const toList = (text: string) => text.split(/[\s,;]+/).map((part) => part.trim()).filter(Boolean); // prettier-ignore
/** Campaigns' own rules: where they send from, when, how fast, and what every cold email ends with. */
export function OutreachSection({ canEdit }: SectionProps) {
  const queryClient = useQueryClient();
  const query = useGetOutreachSettings();
  const { draft, patch } = useDraft<OutreachSettingsView>(query.data);
  const [domains, setDomains] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  if (query.isLoading) return <Skeleton className="h-96" />;
  if (query.error || !query.data || !draft) return <ErrorState title="Outreach settings didn't load" />;
  const view = query.data;
  const editable = canEdit && view.can_edit;
  const save = async (fields: readonly Field[]) => {
    setSaving(true);
    try {
      queryClient.setQueryData(getGetOutreachSettingsQueryKey(), await saveOutreachSettings(changedFields(view, draft, fields)));
      if (fields.includes("domains")) setDomains(null);
      toast.success("Outreach saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save that");
    } finally {
      setSaving(false);
    }
  };
  const barFor = (fields: readonly Field[]) =>
    editable
      ? {
          dirty: Object.keys(changedFields(view, draft, fields)).length > 0,
          saving,
          onSave: () => void save(fields),
          onDiscard: () => {
            patch(Object.fromEntries(fields.map((key) => [key, view[key]])) as Partial<OutreachSettingsView>);
            if (fields.includes("domains")) setDomains(null);
          },
        }
      : undefined;
  return (
    <div className="flex flex-col gap-4">
      <SettingsCard title="Campaigns" icon={<PenLine aria-hidden className="size-4 text-fg-muted" />} description="What a new campaign starts from, and who it leaves alone." save={barFor(CARD_FIELDS.campaigns)}>
        <SettingRow label="Default template" description="What an assigned account's campaign starts from.">
          <Select aria-label="Default template" value={draft.default_sequence_id ?? ""} disabled={!editable} onChange={(event) => patch({ default_sequence_id: event.target.value || null })} className="w-full sm:w-64">
            {view.templates.map((template) => (
              <option key={template.id} value={template.id}>
                {template.name}
              </option>
            ))}
          </Select>
        </SettingRow>
        <SettingRow label="P.S. line" description="Added to every cold email, and not to replies. There's no unsubscribe link or postal address." stacked>
          <Input aria-label="P.S. line" value={draft.ps_line} disabled={!editable} maxLength={500} onChange={(event) => patch({ ps_line: event.target.value })} />
        </SettingRow>
        <SettingRow label="Stages that keep someone out" description="Someone whose account has an open deal in one of these can't join a campaign.">
          <MultiSelect label="Stages" options={view.stages.map((stage) => ({ value: stage.id, label: stage.label }))} value={draft.late_stages ?? []} onChange={(late_stages) => patch({ late_stages })} />
        </SettingRow>
      </SettingsCard>
      <SettingsCard title="Sending" icon={<Send aria-hidden className="size-4 text-fg-muted" />} description="When campaign emails go, in each contact's own time zone." save={barFor(CARD_FIELDS.sending)}>
        <SettingRow label="Send window" description="Monday to Friday.">
          <span className="flex items-center gap-2 text-sm text-fg">
            <Input type="time" aria-label="Send window start" value={draft.window_start} disabled={!editable} onChange={(event) => patch({ window_start: event.target.value })} className="w-28" />
            to
            <Input type="time" aria-label="Send window end" value={draft.window_end} disabled={!editable} onChange={(event) => patch({ window_end: event.target.value })} className="w-28" />
          </span>
        </SettingRow>
        <SettingRow label="New people a day, per rep" description="Empty: whatever their inboxes can carry after follow-ups.">
          <Input type="number" min={0} max={500} aria-label="New people a day, per rep" value={draft.new_per_day ?? ""} disabled={!editable} onChange={(event) => patch({ new_per_day: event.target.value === "" ? null : Number(event.target.value) })} className="w-24" />
        </SettingRow>
        <SettingRow label="Reps can send now outside the person's hours" description="Send now asks first when it's after hours for them. Off, it only sends now inside their hours.">
          <Switch checked={draft.send_now_outside_hours ?? true} disabled={!editable} label={draft.send_now_outside_hours === false ? "Only inside their hours" : "Outside their hours too"} onChange={(send_now_outside_hours) => patch({ send_now_outside_hours })} />
        </SettingRow>
        <SettingRow label="Email checks a day, per rep" description="Validate email on a card. Each one is a MoltSets lookup.">
          <Input type="number" min={0} max={500} aria-label="Email checks a day, per rep" value={draft.email_checks_per_day ?? 40} disabled={!editable} onChange={(event) => patch({ email_checks_per_day: Number(event.target.value) })} className="w-24" />
        </SettingRow>
      </SettingsCard>
      <SettingsCard title="Outreach inboxes" icon={<Inbox aria-hidden className="size-4 text-fg-muted" />} description="The domains reps' outreach inboxes live on, and how hard each one works." save={barFor(CARD_FIELDS.inboxes)}>
        <SettingRow label="Outreach domains" description="Counted as warmed: a new inbox or alias on one sends from day one, climbing the ramp to its cap. Never beacon.li." stacked>
          <Input aria-label="Outreach domains" placeholder="getbeacon.io, trybeacon.co" value={domains ?? (draft.domains ?? []).join(", ")} disabled={!editable} onChange={(event) => { setDomains(event.target.value); patch({ domains: toList(event.target.value) }); }} /> {/* prettier-ignore */}
        </SettingRow>
        <SettingRow label="Emails a day, per inbox">
          <NumberField label="Emails a day, per inbox" value={draft.inbox_cap} min={1} max={200} disabled={!editable} onChange={(inbox_cap) => patch({ inbox_cap })} />
        </SettingRow>
        <SettingRow label="Outreach a day, per main mailbox" description="Across all the send-as aliases of one mailbox connected in Connections (beacon.li, or a second one such as beaconli.com), on top of each alias's own cap. Mail the rep writes themselves never counts. The aliases of an outreach inbox with its own login share this limit too, on top of what the inbox sends itself.">
          <NumberField label="Outreach a day, per main mailbox" value={draft.alias_mailbox_cap ?? 40} min={1} max={500} disabled={!editable} onChange={(alias_mailbox_cap) => patch({ alias_mailbox_cap })} />
        </SettingRow>
        <SettingRow label="Ramp, week 1" description="A day, for an inbox's first week after warm-up.">
          <NumberField label="Ramp, week 1" value={draft.ramp_week_1} min={1} max={200} disabled={!editable} onChange={(ramp_week_1) => patch({ ramp_week_1 })} />
        </SettingRow>
        <SettingRow label="Ramp, week 2">
          <NumberField label="Ramp, week 2" value={draft.ramp_week_2} min={1} max={200} disabled={!editable} onChange={(ramp_week_2) => patch({ ramp_week_2 })} />
        </SettingRow>
        <SettingRow label="Sends before an inbox can pause" description="An inbox is never paused for bounces until it has sent this many in the last 7 days. With fewer, one bounce would look like a high rate.">
          <NumberField label="Sends before an inbox can pause" value={draft.bounce_min_sends ?? 50} min={10} max={200} disabled={!editable} onChange={(bounce_min_sends) => patch({ bounce_min_sends })} />
        </SettingRow>
        <SettingRow label="Pause an inbox at" description={`Bounces over 7 days, with at least ${draft.bounce_min_sends ?? 50} sends.`}>
          <NumberField label="Pause an inbox at" value={Math.round(draft.bounce_pause_rate * 1000) / 10} min={0.5} max={20} unit="%" disabled={!editable} onChange={(percent) => patch({ bounce_pause_rate: percent / 100 })} />
        </SettingRow>
      </SettingsCard>
      <WritingRulesCard canEdit={canEdit} />
      <ReplyToneCard canEdit={canEdit} />
    </div>
  );
}
