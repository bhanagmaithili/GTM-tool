import { useQueryClient } from "@tanstack/react-query";
import { Linkedin } from "lucide-react";
import { useState } from "react";

import { getGetLinkedinSendSettingsQueryKey, resumeLinkedinSendPerson, saveLinkedinSendPerson, saveLinkedinSendSettings, useGetLinkedinSendSettings } from "@/shared/api/generated/linkedin-send/linkedin-send";
import type { SendLimits, SendOverview, SendRepChange, SendRepView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { Badge, Button, ErrorState, Input, Select, Skeleton, Switch, toast } from "@/shared/ui";
import { NumberField } from "@/features/settings/ui/fields";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { useDraft } from "@/features/settings/useDraft";
import { CatchUpForRep } from "@/features/settings/watchtower/CatchUpForRep";
import { WatchtowerDownloadRows } from "./WatchtowerDownloadRows";
import { WatchtowerEvents } from "./WatchtowerEvents";

const MODES = [
  { value: "auto", label: "Auto" },
  { value: "assisted", label: "Assisted" },
  { value: "off", label: "Off" },
] as const;
// The same places as Watchtower's own menu. Reps in India often work US hours, so a computer's clock can't decide.
const ZONES = [
  { value: "", label: "Their computer" },
  { value: "America/Los_Angeles", label: "US Pacific" },
  { value: "America/Denver", label: "US Mountain" },
  { value: "America/Chicago", label: "US Central" },
  { value: "America/New_York", label: "US Eastern" },
  { value: "Europe/London", label: "UK" },
  { value: "Asia/Kolkata", label: "India" },
];
const HEADINGS = ["Rep", "On", "Mode", "Working hours in", "Requests today", "This week", "Messages today", "Accepted (7 days)", "Waiting", "Last check-in", "Watchtower", "Monitor", "Confirmed (today / 7 days)", "Status"];
const VERSION = /^\d+\.\d+\.\d+$/;

function RepStatus({ person, off, onResume }: { person: SendRepView; off: boolean; onResume: () => void }) {
  if (!person.paused_until) return person.warnings.length ? <span className="text-xs text-fg-muted">{person.warnings.length} this week</span> : <span className="text-fg-muted">OK</span>;
  return (
    <span className="flex flex-col gap-0.5">
      <span className="flex items-center gap-1.5">
        <Badge tone="warning">Paused</Badge>
        <Button size="xs" variant="ghost" disabled={off} onClick={onResume}>
          End pause
        </Button>
      </span>
      {/* Why, and until when, on the row itself: Annie needn't hover to see it (5 Nov 2026). */}
      <span className="max-w-64 text-xs break-words text-fg-muted">
        {person.pause_reason ?? "Paused"} Until {formatDateTime(person.paused_until)}.
      </span>
    </span>
  );
}

function People({ view, onSaved }: { view: SendOverview; onSaved: (next: SendOverview) => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const change = async (person: SendRepView, work: () => Promise<SendOverview>) => {
    setBusy(person.user.id);
    try {
      onSaved(await work());
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't change that");
    } finally {
      setBusy(null);
    }
  };
  const save = (person: SendRepView, body: SendRepChange) => change(person, () => saveLinkedinSendPerson(person.user.id, body));
  return (
    <div className="min-w-0 overflow-x-auto">
      <p className="px-4 pb-2 text-xs text-fg-muted">
        Watchtower {view.read_only_min_version ?? "0.3.9"} or later no longer sends: the rep pastes and sends on LinkedIn, and it confirms the step from their own screen. Reps on an older one are asked to update.
        Its message monitor skips group chats and drops conversations with anyone who isn't a prospect, without storing them. The limits are the rep's own.
      </p>
      <table className="w-full min-w-[56rem] text-left text-sm">
        <thead className="text-xs text-fg-muted">
          <tr>
            {HEADINGS.map((label) => (
              <th key={label} scope="col" className="px-4 py-2 font-normal whitespace-nowrap">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line-subtle">
          {view.people.map((person) => {
            const off = !view.can_edit || busy === person.user.id;
            return (
              <tr key={person.user.id}>
                <td className="px-4 py-2 font-medium whitespace-nowrap text-fg">{person.user.name}</td>
                <td className="px-4 py-2">
                  <Switch checked={person.enabled} disabled={off} label={`LinkedIn sending for ${person.user.name}`} onChange={(enabled) => void save(person, { enabled })} />
                </td>
                <td className="px-4 py-2">
                  <Select aria-label={`Mode for ${person.user.name}`} value={person.mode} disabled={off} className="h-8 w-28" onChange={(event) => void save(person, { mode: event.target.value as SendRepChange["mode"] })}>
                    {MODES.map((mode) => (
                      <option key={mode.value} value={mode.value}>
                        {mode.label}
                      </option>
                    ))}
                  </Select>
                </td>
                <td className="px-4 py-2">
                  <Select aria-label={`Working hours for ${person.user.name}`} value={person.timezone_set ?? ""} disabled={off} className="h-8 w-36" onChange={(event) => void save(person, { timezone_set: event.target.value || null })}>
                    {ZONES.map((zone) => (
                      <option key={zone.value} value={zone.value}>
                        {zone.label}
                      </option>
                    ))}
                  </Select>
                  {person.any_hours ? <p className="mt-1 text-xs text-fg-muted">Any time, set in Watchtower</p> : !person.timezone_set && person.timezone_seen ? <p className="mt-1 text-xs text-fg-muted">{person.timezone_seen}</p> : null}
                </td>
                <td className="px-4 py-2 tabular-nums">{person.connects_today}</td>
                <td className="px-4 py-2 tabular-nums">{person.connects_week}</td>
                <td className="px-4 py-2 tabular-nums">{person.messages_today}</td>
                <td className="px-4 py-2 tabular-nums">{person.accepted_week}</td>
                <td className="px-4 py-2 tabular-nums">{person.waiting}</td>
                <td className="px-4 py-2 whitespace-nowrap text-fg-muted">{person.last_poll_at ? formatRelative(person.last_poll_at) : "Never"}</td>
                <td className="px-4 py-2 whitespace-nowrap">{person.update_required ? <Badge tone="warning">{person.version ?? "Old"}: update</Badge> : <span className="text-fg-muted">{person.version ?? "None"}</span>}</td>
                <td className="px-4 py-2 whitespace-nowrap text-fg-muted">{person.monitor_last_at ? `On, ${formatRelative(person.monitor_last_at)}` : person.running_read_only ? "Off in their popup" : "Not seen"}</td>
                <td className="px-4 py-2 tabular-nums">
                  {person.confirmed_today ?? 0} / {person.confirmed_week ?? 0}
                </td>
                <td className="px-4 py-2 whitespace-nowrap">
                  <RepStatus person={person} off={off} onResume={() => void change(person, () => resumeLinkedinSendPerson(person.user.id))} />
                  <WatchtowerEvents name={person.user.name} lines={person.diag} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** Watchtower sending approved LinkedIn steps from each rep's own LinkedIn (spec 36): the kill switch, the limits, and who's on. */
export function LinkedInSendCard() {
  const people = useGetLinkedinSendSettings().data?.people;
  return (
    <div className="flex flex-col gap-4">
      <LinkedInSendSettings />
      {people ? <CatchUpForRep people={people} /> : null}
    </div>
  );
}

function LinkedInSendSettings() {
  const queryClient = useQueryClient();
  const query = useGetLinkedinSendSettings();
  const { draft, patch, dirty, discard, commit } = useDraft<SendLimits>(query.data?.limits);
  const [saving, setSaving] = useState(false);
  if (query.isLoading) return <Skeleton className="h-64" />;
  if (query.error || !query.data || !draft) return <ErrorState title="LinkedIn sending didn't load" />;
  const view = query.data;
  const editable = view.can_edit;
  const most = view.hard_max;
  const onSaved = (next: SendOverview) => queryClient.setQueryData(getGetLinkedinSendSettingsQueryKey(), next);
  const save = async () => {
    setSaving(true);
    try {
      const next = await saveLinkedinSendSettings(draft);
      onSaved(next);
      // The server tidies the link and the note, so what it kept is what's saved.
      commit(next.limits);
      toast.success("LinkedIn sending saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save LinkedIn sending");
    } finally {
      setSaving(false);
    }
  };
  return (
    <SettingsCard
      tour="linkedin-send-card"
      title="LinkedIn sending"
      icon={<Linkedin aria-hidden className="size-4 text-fg-muted" />}
      status={draft.enabled ? <Badge tone="success">On</Badge> : <Badge tone="neutral">Off</Badge>}
      description="Watchtower sends a rep's approved connection requests and messages from their own LinkedIn, slowly, while their LinkedIn tab is open. It sends exactly the approved words and nothing else. Automating LinkedIn can get an account restricted, so the limits stay low."
      save={editable ? { dirty, saving, onSave: save, onDiscard: discard, disabled: draft.min_delay_s > draft.max_delay_s || !VERSION.test(draft.min_version ?? "") || Boolean(draft.download_version && !VERSION.test(draft.download_version)) } : undefined}
    >
      <SettingRow label="Kill switch" description="Off stops every rep within 5 minutes. Their LinkedIn steps then stay manual tasks.">
        <Switch checked={draft.enabled} disabled={!editable} label={draft.enabled ? "Sending on" : "Sending off"} onChange={(enabled) => patch({ enabled })} />
      </SettingRow>
      <SettingRow label="Connection requests a day, per rep" description={`At most ${most.daily_connect_cap}.`}>
        <NumberField label="Connection requests a day" value={draft.daily_connect_cap} min={0} max={most.daily_connect_cap} disabled={!editable} onChange={(daily_connect_cap) => patch({ daily_connect_cap })} />
      </SettingRow>
      <SettingRow label="Connection requests a week, per rep" description={`At most ${most.weekly_connect_cap}.`}>
        <NumberField label="Connection requests a week" value={draft.weekly_connect_cap} min={0} max={most.weekly_connect_cap} disabled={!editable} onChange={(weekly_connect_cap) => patch({ weekly_connect_cap })} />
      </SettingRow>
      <SettingRow label="Messages a day, per rep" description={`At most ${most.daily_message_cap}.`}>
        <NumberField label="Messages a day" value={draft.daily_message_cap} min={0} max={most.daily_message_cap} disabled={!editable} onChange={(daily_message_cap) => patch({ daily_message_cap })} />
      </SettingRow>
      <SettingRow label="Shortest pause between actions" description={`At least ${most.min_delay_s} seconds.`}>
        <NumberField label="Shortest pause" value={draft.min_delay_s} min={most.min_delay_s} max={600} unit="seconds" disabled={!editable} onChange={(min_delay_s) => patch({ min_delay_s })} />
      </SettingRow>
      <SettingRow label="Longest pause between actions">
        <NumberField label="Longest pause" value={draft.max_delay_s} min={most.min_delay_s} max={600} unit="seconds" disabled={!editable} onChange={(max_delay_s) => patch({ max_delay_s })} />
      </SettingRow>
      <SettingRow label="Working hours" description="Weekdays, in each rep's own time zone.">
        <span className="flex items-center gap-2">
          <Input aria-label="Starts at" type="time" value={draft.hours_start} disabled={!editable} onChange={(event) => patch({ hours_start: event.target.value })} className="w-28" />
          <span className="text-fg-muted">to</span>
          <Input aria-label="Ends at" type="time" value={draft.hours_end} disabled={!editable} onChange={(event) => patch({ hours_end: event.target.value })} className="w-28" />
        </span>
      </SettingRow>
      <SettingRow label="Pending invitations" description="Requests stop for a rep with more than this many unanswered.">
        <NumberField label="Pending invitations" value={draft.pending_invite_cap} min={0} max={1000} disabled={!editable} onChange={(pending_invite_cap) => patch({ pending_invite_cap })} />
      </SettingRow>
      <SettingRow label="Minimum Watchtower version" description="Anyone older gets nothing to send, is told to update, and can't approve or send emails or LinkedIn messages until they do.">
        <Input aria-label="Minimum Watchtower version" value={draft.min_version ?? ""} disabled={!editable} onChange={(event) => patch({ min_version: event.target.value.trim() })} className="w-28" />
      </SettingRow>
      <WatchtowerDownloadRows view={view} draft={draft} patch={patch} editable={editable} />
      <People view={view} onSaved={onSaved} />
    </SettingsCard>
  );
}
