import { useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";

import type { SendingSettings, SendingView } from "@/shared/api/generated/model";
import { getGetSendingSettingsQueryKey, useGetSendingSettings, useResumeMailbox, useSaveSendingSettings } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Button, ErrorState, Input, Person, Select, Skeleton, Tag, toast } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";
import { useDraft } from "../useDraft";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const REGIONS = [
  { value: "all", label: "Everywhere" },
  { value: "americas", label: "The Americas" },
  { value: "europe", label: "Europe" },
  { value: "india", label: "India" },
  { value: "apac", label: "Asia-Pacific" },
] as const;

function NumberBox({ value, onChange, min, max, label, className }: { value: number; onChange: (next: number) => void; min: number; max: number; label: string; className?: string }) {
  return (
    <Input
      type="number"
      aria-label={label}
      min={min}
      max={max}
      value={value}
      onChange={(event) => onChange(Math.min(max, Math.max(min, Math.round(Number(event.target.value) || min))))}
      className={cn("w-20", className)}
    />
  );
}

function Mailboxes({ view }: { view: SendingView }) {
  const queryClient = useQueryClient();
  const resume = useResumeMailbox({
    mutation: {
      onSuccess: (next) => {
        queryClient.setQueryData(getGetSendingSettingsQueryKey(), next);
        toast.success("Automatic sends are back on for that mailbox");
      },
      onError: (error) => toast.error(isApiError(error) ? error.message : "It didn't resume"),
    },
  });
  return (
    <SettingsCard
      title="Mailboxes"
      description={`Sends and bounces over the last 7 days. A mailbox whose bounces pass ${Math.round(view.settings.bounce_pause_rate * 1000) / 10}% (after ${view.bounce_min_sends} sends) stops sending on its own until someone resumes it.`}
    >
      {view.mailboxes.length ? (
        view.mailboxes.map((box) => (
          <SettingRow
            key={box.sender.id}
            label={<Person name={box.sender.name} />}
            description={`${formatNumber(box.sent_7d)} sent · ${formatNumber(box.bounced_7d)} bounced (${Math.round(box.bounce_rate * 1000) / 10}%)`}
          >
            <span className="flex items-center gap-2">
              {box.connected ? null : <Tag color="amber">Gmail not connected</Tag>}
              {box.paused ? <Tag color="red">Paused for bounces</Tag> : <Tag color="green">Sending</Tag>}
              {box.paused && view.can_edit ? (
                <Button size="sm" loading={resume.isPending} onClick={() => resume.mutate({ userId: box.sender.id })}>
                  Resume
                </Button>
              ) : null}
            </span>
          </SettingRow>
        ))
      ) : (
        <SettingRow label="No one is sending yet" description="Mailboxes show here once a sequence has sent from them." />
      )}
    </SettingsCard>
  );
}

/** Settings → Sequences: when and how fast sequences send, which days are holidays, and each mailbox's health. */
export function SequencesSection(_props: SectionProps) {
  const queryClient = useQueryClient();
  const view = useGetSendingSettings();
  const { draft, patch, dirty, discard, commit } = useDraft<SendingSettings>(view.data?.settings);
  const save = useSaveSendingSettings();
  if (view.isLoading) return <Skeleton className="h-96" />;
  if (view.error || !view.data || !draft) return <ErrorState title="Couldn't load the sending rules" action={<Button onClick={() => void view.refetch()}>Try again</Button>} />;
  const canEdit = view.data.can_edit;
  const s = draft;

  const store = async () => {
    try {
      const next = await save.mutateAsync({ data: s });
      queryClient.setQueryData(getGetSendingSettingsQueryKey(), next);
      commit(next.settings);
      toast.success("Sending rules saved", { description: "They apply from the next send." });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "They didn't save");
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <fieldset disabled={!canEdit} className="flex min-w-0 flex-col gap-4">
        <SettingsCard
          title="Sending rules"
          description="Every sequence follows these, in each person's time zone; a sequence can set its own hours and reply rule."
          readOnlyNote={canEdit ? undefined : "Changing these needs the “Set sending rules” permission."}
          save={{ dirty, saving: save.isPending, onSave: () => void store(), onDiscard: discard, disabled: !s.days.length || s.window_end <= s.window_start || s.holidays.some((h) => !h.date || !h.name.trim()) }}
        >
          <SettingRow label="Sending hours" description="Emails go out between these times on these days, never at night or on weekends unless you add them.">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <Input type="time" aria-label="From" className="w-28" value={s.window_start} onChange={(event) => patch({ window_start: event.target.value })} />
              <span className="text-fg-muted">to</span>
              <Input type="time" aria-label="Until" className="w-28" value={s.window_end} onChange={(event) => patch({ window_end: event.target.value })} />
            </div>
          </SettingRow>
          <SettingRow label="Sending days">
            <div className="flex flex-wrap gap-1" role="group" aria-label="Sending days">
              {DAYS.map((label, day) => {
                const on = s.days.includes(day);
                return (
                  <button
                    key={label}
                    type="button"
                    aria-pressed={on}
                    onClick={() => patch({ days: on ? s.days.filter((d) => d !== day) : [...s.days, day].sort() })}
                    className={cn(
                      "h-7 rounded-md border px-2 text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                      on ? "border-accent bg-accent-soft text-fg" : "border-line text-fg-muted hover:text-fg",
                    )}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
          </SettingRow>
          <SettingRow label="Emails a day, per mailbox" description="First emails and follow-ups alike. 40 keeps a Gmail mailbox well clear of spam filters.">
            <NumberBox label="Daily cap" min={1} max={500} value={s.daily_cap} onChange={(daily_cap) => patch({ daily_cap })} />
          </SettingRow>
          <SettingRow label="Gap between sends" description="A random wait in this range between two emails from the same mailbox, so it reads like a person.">
            <div className="flex items-center gap-2 text-sm">
              <NumberBox label="Shortest gap" min={1} max={60} value={s.min_gap_minutes} onChange={(min_gap_minutes) => patch({ min_gap_minutes, max_gap_minutes: Math.max(min_gap_minutes, s.max_gap_minutes) })} />
              <span className="text-fg-muted">to</span>
              <NumberBox label="Longest gap" min={1} max={120} value={s.max_gap_minutes} onChange={(max_gap_minutes) => patch({ max_gap_minutes: Math.max(max_gap_minutes, s.min_gap_minutes) })} />
              <span className="text-fg-muted">minutes</span>
            </div>
          </SettingRow>
          <SettingRow label="Hold off if a teammate reached them lately" description="Someone contacted in the last this-many days by another rep can't join a sequence. 0 turns it off.">
            <span className="flex items-center gap-2 text-sm">
              <NumberBox label="Days" min={0} max={90} value={s.recent_contact_days} onChange={(recent_contact_days) => patch({ recent_contact_days })} />
              <span className="text-fg-muted">days</span>
            </span>
          </SettingRow>
          <SettingRow label="When someone replies" description="A reply always stops that person; this decides about their colleagues.">
            <Select aria-label="When someone replies" className="w-64" value={s.reply_scope} onChange={(event) => patch({ reply_scope: event.target.value as SendingSettings["reply_scope"] })}>
              <option value="person">Only that person stops</option>
              <option value="company">Everyone at their company stops</option>
            </Select>
          </SettingRow>
          <SettingRow label="Pause a mailbox when bounces pass" description="Out of its sends over the last 7 days, once it has sent 20.">
            <span className="flex items-center gap-2 text-sm">
              <NumberBox
                label="Bounce rate"
                min={1}
                max={50}
                value={Math.round(s.bounce_pause_rate * 100)}
                onChange={(percent) => patch({ bounce_pause_rate: percent / 100 })}
              />
              <span className="text-fg-muted">%</span>
            </span>
          </SettingRow>
          <SettingRow label="Holidays" description="No emails on these days for people in that region; tasks due that day move to the next working day." stacked>
            <div className="flex flex-col gap-2">
              {s.holidays.map((holiday, index) => (
                <div key={index} className="flex flex-wrap items-center gap-2">
                  <Input type="date" aria-label="Date" className="w-40" value={holiday.date} onChange={(event) => patch({ holidays: s.holidays.map((h, i) => (i === index ? { ...h, date: event.target.value } : h)) })} />
                  <Input aria-label="Name" className="w-48" value={holiday.name} placeholder="Diwali" onChange={(event) => patch({ holidays: s.holidays.map((h, i) => (i === index ? { ...h, name: event.target.value } : h)) })} />
                  <Select aria-label="Where" className="w-40" value={holiday.region ?? "all"} onChange={(event) => patch({ holidays: s.holidays.map((h, i) => (i === index ? { ...h, region: event.target.value as (typeof REGIONS)[number]["value"] } : h)) })}>
                    {REGIONS.map((region) => (
                      <option key={region.value} value={region.value}>
                        {region.label}
                      </option>
                    ))}
                  </Select>
                  <Button size="icon" variant="ghost" aria-label={`Remove ${holiday.name || "this holiday"}`} onClick={() => patch({ holidays: s.holidays.filter((_, i) => i !== index) })}>
                    <Trash2 />
                  </Button>
                </div>
              ))}
              <Button size="sm" className="self-start" onClick={() => patch({ holidays: [...s.holidays, { date: "", name: "", region: "all" }] })}>
                <Plus /> Add a holiday
              </Button>
            </div>
          </SettingRow>
        </SettingsCard>
      </fieldset>
      <Mailboxes view={view.data} />
    </div>
  );
}
