import { useQueryClient } from "@tanstack/react-query";

import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { useDraft } from "@/features/settings/useDraft";
import type { SequenceDetail, SequenceSettings } from "@/shared/api/generated/model";
import { getGetSequenceDetailQueryKey, getListSequencesQueryKey, useUpdateSequence } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { cn } from "@/shared/lib/cn";
import { formatDate } from "@/shared/lib/format";
import { Input, Select, Switch, Textarea, toast } from "@/shared/ui";
import { people } from "./labels";
import { daysText, effectiveRules } from "./rules";
import { useWorkspaceRules } from "./useWorkspaceRules";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

interface Form {
  name: string;
  description: string;
  shared: boolean;
  settings: SequenceSettings;
}

const formOf = (detail: SequenceDetail): Form => ({
  name: detail.name,
  description: detail.description ?? "",
  shared: detail.shared,
  settings: { window_start: null, window_end: null, days: null, reply_scope: null, stop_on_meeting: true, stop_on_deal: true, ...detail.settings },
});

/** The sequence's own name, sharing, sending hours and stop rules, and its versions. */
export function SettingsTab({ detail }: { detail: SequenceDetail }) {
  const queryClient = useQueryClient();
  const workspace = useWorkspaceRules(detail);
  const { draft, patch, dirty, discard, commit } = useDraft<Form>(formOf(detail));
  const update = useUpdateSequence();
  if (!draft) return null;
  const s = draft.settings;
  const own = Boolean(s.window_start);
  const base = effectiveRules({}, workspace);
  const set = (changes: Partial<SequenceSettings>) => patch({ settings: { ...s, ...changes } });
  const readOnly = !detail.can_edit;

  const save = async () => {
    try {
      const saved = await update.mutateAsync({
        sequenceId: detail.id,
        data: { name: draft.name.trim() || detail.name, description: draft.description.trim() || null, shared: draft.shared, settings: draft.settings },
      });
      queryClient.setQueryData(getGetSequenceDetailQueryKey(detail.id), saved);
      void queryClient.invalidateQueries({ queryKey: getListSequencesQueryKey() });
      commit(formOf(saved));
      toast.success("Saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "It didn't save");
    }
  };

  return (
    <div className="flex max-w-3xl flex-col gap-4 px-4 py-5 md:px-6">
      <fieldset disabled={readOnly} className="flex min-w-0 flex-col gap-4">
        <SettingsCard
          title="This sequence"
          description={`Its own rules come first; anything left to the workspace follows Settings → ${detail.reviewed ? "Outreach" : "Sequences"}.`}
          readOnlyNote={readOnly ? `Only ${detail.owner?.name ?? "its owner"} or an admin changes these.` : undefined}
          save={{ dirty, saving: update.isPending, onSave: () => void save(), onDiscard: discard }}
        >
          <SettingRow label="Name" stacked>
            <Input value={draft.name} onChange={(event) => patch({ name: event.target.value })} maxLength={200} />
          </SettingRow>
          <SettingRow label="What it's for" stacked>
            <Textarea rows={2} value={draft.description} onChange={(event) => patch({ description: event.target.value })} maxLength={1000} placeholder="Who it's for, and when to use it" />
          </SettingRow>
          <SettingRow label="Shared with the team" description={draft.shared ? "Everyone sees it and can add people; only you or an admin change it." : "Only you see it."}>
            <Switch label="Shared with the team" checked={draft.shared} onChange={(shared) => patch({ shared })} />
          </SettingRow>
          <SettingRow
            label="Its own sending hours"
            description={own ? "In each person's time zone." : `Off: ${detail.reviewed ? "Settings → Outreach's" : "the workspace's"} ${daysText(base.days)}, ${base.start}–${base.end}.`}
          >
            <Switch
              label="Its own sending hours"
              checked={own}
              onChange={(on) => set(on ? { window_start: base.start, window_end: base.end, days: base.days } : { window_start: null, window_end: null, days: null })}
            />
          </SettingRow>
          {own ? (
            <SettingRow label="Hours and days" stacked>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <Input type="time" aria-label="From" className="w-28" value={s.window_start ?? ""} onChange={(event) => set({ window_start: event.target.value })} />
                <span className="text-fg-muted">to</span>
                <Input type="time" aria-label="Until" className="w-28" value={s.window_end ?? ""} onChange={(event) => set({ window_end: event.target.value })} />
                <div className="flex flex-wrap gap-1" role="group" aria-label="Sending days">
                  {DAYS.map((label, day) => {
                    const on = (s.days ?? []).includes(day);
                    return (
                      <button
                        key={label}
                        type="button"
                        aria-pressed={on}
                        onClick={() => set({ days: on ? (s.days ?? []).filter((d) => d !== day) : [...(s.days ?? []), day].sort() })}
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
              </div>
            </SettingRow>
          ) : null}
          {detail.reviewed ? (
            <SettingRow label="This campaign's own prompt" description="Optional. Anything its drafts should do beyond Settings → Prompts." stacked>
              <Textarea aria-label="This campaign's own prompt" rows={3} maxLength={4000} value={s.general_prompt ?? ""} onChange={(event) => set({ general_prompt: event.target.value || null })} placeholder="Say, this one's for existing Beacon champions who changed jobs, so open with that" />
            </SettingRow>
          ) : null}
          <SettingRow label="Who it is for" description="Inbound sequences are for people who came to us (a form, an ad, an event). Only inbound ones can be picked for a marketing lead type in Settings.">
            <Select aria-label="Who it is for" className="w-64" value={s.audience ?? "outbound"} onChange={(event) => set({ audience: event.target.value as "inbound" | "outbound" })}>
              <option value="outbound">Outbound: people we reach out to</option>
              <option value="inbound">Inbound: people who came to us</option>
            </Select>
          </SettingRow>
          <SettingRow label="When someone replies" description="A reply always stops that person.">
            <Select aria-label="When someone replies" className="w-64" value={s.reply_scope ?? ""} onChange={(event) => set({ reply_scope: (event.target.value || null) as SequenceSettings["reply_scope"] })}>
              <option value="">Workspace rule ({base.company ? "their company stops" : "only they stop"})</option>
              <option value="person">Only that person stops</option>
              <option value="company">Everyone at their company stops</option>
            </Select>
          </SettingRow>
          <SettingRow label="Stop when a meeting is booked">
            <Switch label="Stop when a meeting is booked" checked={s.stop_on_meeting !== false} onChange={(on) => set({ stop_on_meeting: on })} />
          </SettingRow>
          <SettingRow label="Stop when a deal opens on their account">
            <Switch label="Stop when a deal opens on their account" checked={s.stop_on_deal !== false} onChange={(on) => set({ stop_on_deal: on })} />
          </SettingRow>
          <SettingRow
            label="Always on"
            description={detail.reviewed ? "An opt-out or do not contact stops them everywhere. A bounce skips their email steps until prospecting finds a new address. An out-of-office pauses them until they're back." : "A bounce, an opt-out or do not contact stops them everywhere; an out-of-office pauses them until they're back."}
          />
        </SettingsCard>
      </fieldset>
      <SettingsCard title="Versions" description="Each publish makes a version. People stay on the version they started.">
        {detail.versions.length ? (
          detail.versions.map((version) => (
            <SettingRow
              key={version.id}
              label={`Version ${version.number}${version.status === "published" ? " · live" : ""}`}
              description={[version.published_at ? `Published ${formatDate(version.published_at)}` : null, version.by?.name, version.note].filter(Boolean).join(" · ")}
            >
              <span className="text-sm text-fg-muted">{people(version.people)}</span>
            </SettingRow>
          ))
        ) : (
          <SettingRow label="Not published yet" description="When you change a live sequence, earlier versions appear here." />
        )}
      </SettingsCard>
    </div>
  );
}
