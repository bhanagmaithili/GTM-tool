import { useQueryClient } from "@tanstack/react-query";
import { Mail } from "lucide-react";
import { useState } from "react";

import type { NotificationsOverview, SettingsBody } from "@/shared/api/generated/model";
import { getGetNotificationsQueryKey, saveNotificationSettings, useGetNotifications } from "@/shared/api/generated/notifications/notifications";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { isApiError } from "@/shared/api/http";
import { ErrorState, Input, Select, Skeleton, Switch, toast } from "@/shared/ui";
import type { SectionProps } from "@/features/settings/sectionProps";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { useDraft } from "@/features/settings/useDraft";
import { ChatSpacesCard } from "./ChatSpacesCard";
import { PeopleField } from "./PeopleField";
import { RulesCard } from "./RulesCard";
import { DealLadderCard } from "./DealLadderCard";
import { SendLogCard } from "./SendLogCard";

/** What the CRM posts and emails from rules: where it goes, who stands in, and how every send went. */
export function NotificationsSection({ canEdit }: SectionProps) {
  const queryClient = useQueryClient();
  const query = useGetNotifications({ query: { refetchInterval: 60_000 } });
  const { data: team } = useListTeamMembers({ query: { staleTime: 5 * 60_000 } });
  const { draft, patch, dirty, discard } = useDraft<SettingsBody>(query.data?.settings);
  const [saving, setSaving] = useState(false);
  if (query.isLoading) return <Skeleton className="h-96" />;
  if (query.error || !query.data || !draft) return <ErrorState title="Notifications didn't load" />;
  const view = query.data;
  const editable = canEdit && view.can_edit;
  const onSaved = (next: NotificationsOverview) => queryClient.setQueryData(getGetNotificationsQueryKey(), next);
  const save = async () => {
    setSaving(true);
    try {
      onSaved(await saveNotificationSettings(draft));
      toast.success("Notifications saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save that");
    } finally {
      setSaving(false);
    }
  };
  const ids = draft.chat_user_ids ?? {};
  return (
    <div className="flex flex-col gap-4">
      {!view.production ? <p className="rounded-lg border border-line bg-tag-amber-bg px-4 py-2.5 text-sm text-tag-amber-fg">This isn't production: chat only reaches allowlisted spaces, and email only allowlisted addresses. Everything else shows as skipped in the log.</p> : null}
      <SettingsCard tour="notifications-delivery" title="Delivery" icon={<Mail aria-hidden className="size-4 text-fg-muted" />} description="Whether anything goes out, who stands in when an alert has no owner, and who email comes from." save={editable ? { dirty, saving, onSave: save, onDiscard: discard } : undefined}>
        <SettingRow label="Send notifications" description="Off stops every post and email at once, including what's queued. It's logged as skipped and isn't sent later. A test you press still goes.">
          <Switch checked={!draft.paused} disabled={!editable} label={draft.paused ? "Paused" : "On"} onChange={(on) => patch({ paused: !on })} />
        </SettingRow>
        <SettingRow label="Intent silent mode" description="On: intent results are stored and shown with a Silent label, and nobody gets an email, chat message, push or task. Off: new alerts go out as usual. What was stored while silent isn't sent later.">
          <Switch checked={draft.intent_silent_mode ?? true} disabled={!editable} label={(draft.intent_silent_mode ?? true) ? "Silent" : "Sending"} onChange={(on) => patch({ intent_silent_mode: on })} />
        </SettingRow>
        <SettingRow label="Fallback list" description="Alerts reach the AE, else the SDR, else these people, marked “needs an owner on priority”.">
          <PeopleField label="People" team={team} value={draft.fallback_emails ?? []} onChange={(fallback_emails) => patch({ fallback_emails })} />
        </SettingRow>
        <SettingRow label="Sales sourcing reviewers" description="Hear when research is ready or a run goes wrong.">
          <PeopleField label="People" team={team} value={draft.sales_reviewers ?? []} onChange={(sales_reviewers) => patch({ sales_reviewers })} />
        </SettingRow>
        <SettingRow label="Partner sourcing reviewers" description="The same, for the partner section.">
          <PeopleField label="People" team={team} value={draft.partner_reviewers ?? []} onChange={(partner_reviewers) => patch({ partner_reviewers })} />
        </SettingRow>
        <SettingRow label="Send email from" description={view.report_sender ? undefined : "The Report Sender isn't connected, so email sent from it fails until it is, in Settings → Reports."}>
          <Select aria-label="Send from" value={draft.sender_mailbox ?? ""} disabled={!editable} onChange={(event) => patch({ sender_mailbox: event.target.value || null })} className="w-full sm:w-72">
            <option value="">{view.report_sender ? `Report Sender (${view.report_sender})` : "Report Sender (not connected)"}</option>
            {view.sender_options.map((option) => (
              <option key={option.email} value={option.email}>
                {option.label}
              </option>
            ))}
          </Select>
        </SettingRow>
        <details className="px-4 py-3 text-sm">
          <summary className="cursor-pointer font-medium text-fg">Google Chat IDs</summary>
          <p className="mt-1 text-fg-muted">A person is tagged only when their numeric Google Chat ID is filled in here; otherwise their name is written in plain words and nobody is notified. The ID is the number after users/ in the person's Google Chat member link (for example users/1234567890 or just 1234567890).</p>
          <div className="mt-2 flex flex-col gap-2">
            {(team ?? []).map((person) => (
              <label key={person.id} className="flex flex-wrap items-center justify-between gap-2">
                <span className="min-w-0 break-words text-fg">
                  {person.name} <span className="text-xs text-fg-muted">{person.email}</span>
                </span>
                <Input aria-label={`Google Chat ID for ${person.name}`} value={ids[person.email.toLowerCase()] ?? ""} disabled={!editable} onChange={(event) => patch({ chat_user_ids: { ...ids, [person.email.toLowerCase()]: event.target.value } })} className="w-full sm:w-56" />
              </label>
            ))}
          </div>
        </details>
      </SettingsCard>
      <ChatSpacesCard view={view} editable={editable} onSaved={onSaved} />
      <RulesCard view={view} editable={editable} onSaved={onSaved} />
      <DealLadderCard editable={editable} />
      <SendLogCard />
    </div>
  );
}
