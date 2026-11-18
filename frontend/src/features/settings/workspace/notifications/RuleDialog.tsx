import { useEffect, useState } from "react";

import { useGetDealOptions } from "@/shared/api/generated/deals/deals";
import type { NotificationsOverview, RuleAudience, RuleBody, RuleView } from "@/shared/api/generated/model";
import { addNotificationRule, saveNotificationRule } from "@/shared/api/generated/notifications/notifications";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Input, MultiSelect, Select, Switch, Textarea, toast } from "@/shared/ui";
import { TimezoneSelect } from "@/features/settings/ui/fields";
import { audienceFor, bodyOf, BLANK_RULE, DEMOS, HIGH_INTENT, parseEmailList, ruleProblem, tokenHelp, WEEKDAYS } from "./ruleDraft";

const MOTIONS = ["M1", "M2", "M3", "M4"].map((value) => ({ value, label: value }));
const KINDS = [{ value: "buying_signal", label: "Buying signal" }, { value: "deal_risk", label: "Deal risk" }, { value: "deal_acceleration", label: "Deal acceleration" }, { value: "champion_moved", label: "Champion moved" }]; // prettier-ignore
const SEGMENTS = ["active", "hot", "warm", "longtail", "client"].map((value) => ({ value, label: value.charAt(0).toUpperCase() + value.slice(1) }));

function Audience({ title, event, value, onChange }: { title: string; event: string; value: RuleAudience; onChange: (next: RuleAudience) => void }) {
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="mb-1 text-sm font-medium text-fg">{title}</legend>
      {audienceFor(event).map((option) => (
        <label key={option.key} className="flex items-center gap-2 text-sm text-fg">
          <input type="checkbox" className="size-3.5 accent-accent" checked={Boolean(value[option.key])} onChange={(change) => onChange({ ...value, [option.key]: change.target.checked })} />
          {option.label}
        </label>
      ))}
      <Input aria-label={`${title}: other people`} placeholder="Other people, by email" value={(value.emails ?? []).join(", ")} onChange={(change) => onChange({ ...value, emails: parseEmailList(change.target.value) })} />
    </fieldset>
  );
}

/** One rule, whole: what sets it off, what's filtered out, where it goes, who hears, when, and what it says. */
export function RuleDialog({ open, rule, view, onClose, onSaved }: { open: boolean; rule: RuleView | null; view: NotificationsOverview; onClose: () => void; onSaved: (next: NotificationsOverview) => void }) {
  const [draft, setDraft] = useState<RuleBody>(BLANK_RULE);
  const [saving, setSaving] = useState(false);
  const { data: options } = useGetDealOptions({ query: { enabled: open, staleTime: 5 * 60_000 } });
  useEffect(() => {
    if (open) setDraft(bodyOf(rule));
  }, [open, rule]);
  const patch = (changes: Partial<RuleBody>) => setDraft((current) => ({ ...current, ...changes }));
  const filters = draft.filters ?? {};
  const schedule = draft.schedule ?? BLANK_RULE.schedule!;
  const event = view.events.find((item) => item.key === draft.event);
  const isDemos = draft.event === DEMOS;
  const builtIn = Boolean(event?.built_in) || isDemos;
  const hasChat = Boolean(draft.chat_space_id) || Object.values(draft.chat_space_by_workspace ?? {}).some(Boolean);
  const bySide = draft.chat_space_by_workspace ?? {};
  const sideDefault = (side: "partner" | "marketing") => view.spaces.find((space) => space.id === view.side_defaults?.[side])?.name;
  const timed = Boolean(event?.scheduled) || draft.timing === "digest";
  const problem = ruleProblem(draft, builtIn);
  const save = async () => {
    setSaving(true);
    try {
      onSaved(rule ? await saveNotificationRule(rule.id, draft) : await addNotificationRule(draft));
      toast.success("Rule saved");
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save the rule");
    } finally {
      setSaving(false);
    }
  };
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      side="right"
      title={rule ? `Edit ${rule.name}` : "Add a rule"}
      description={event?.description}
      footer={
        <>
          {problem ? <span className="mr-auto self-center text-xs text-fg-muted">{problem}</span> : null}
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={saving || problem !== null} onClick={save}>
            {saving ? "Saving…" : "Save"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <Field label="Name">
          <Input value={draft.name} maxLength={200} onChange={(change) => patch({ name: change.target.value })} />
        </Field>
        <Field label="What sets it off">
          <Select value={draft.event} disabled={Boolean(rule?.key)} onChange={(change) => patch({ event: change.target.value })}>
            {view.events.map((item) => (
              <option key={item.key} value={item.key}>
                {item.label}
              </option>
            ))}
          </Select>
        </Field>
        {!builtIn && draft.event === HIGH_INTENT ? (
          <div className="flex flex-col gap-2">
            <span className="text-sm font-medium text-fg">Only when</span>
            <div className="flex flex-wrap gap-2">
              <MultiSelect label="Stages" options={(options?.stages ?? []).map((stage) => ({ value: stage.id, label: stage.label }))} value={filters.stages ?? []} onChange={(stages) => patch({ filters: { ...filters, stages } })} />
              <MultiSelect label="Motions" options={MOTIONS} value={filters.motions ?? []} onChange={(motions) => patch({ filters: { ...filters, motions } })} />
              <MultiSelect label="Kinds" options={KINDS} value={filters.kinds ?? []} onChange={(kinds) => patch({ filters: { ...filters, kinds } })} />
              <MultiSelect label="Segments" options={SEGMENTS} value={filters.segments ?? []} onChange={(segments) => patch({ filters: { ...filters, segments } })} />
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Intent score at least">
                <Input type="number" min={0} max={10} value={filters.min_score ?? ""} onChange={(change) => patch({ filters: { ...filters, min_score: change.target.value === "" ? null : Number(change.target.value) } })} />
              </Field>
              <Field label="Workspace">
                <Select value={filters.workspace ?? ""} onChange={(change) => patch({ filters: { ...filters, workspace: (change.target.value || null) as "sales" | "partner" | null } })}>
                  <option value="">Sales and Partnerships</option>
                  <option value="sales">Sales only</option>
                  <option value="partner">Partnerships only</option>
                </Select>
              </Field>
              <Field label="Ownership">
                <Select value={filters.owner ?? ""} onChange={(change) => patch({ filters: { ...filters, owner: (change.target.value || null) as "has" | "none" | null } })}>
                  <option value="">Owned or not</option>
                  <option value="has">Has an owner</option>
                  <option value="none">Nobody owns it</option>
                </Select>
              </Field>
            </div>
            <label className="flex items-center gap-2 text-sm text-fg">
              <input type="checkbox" className="size-3.5 accent-accent" checked={Boolean(draft.exclusive)} onChange={(change) => patch({ exclusive: change.target.checked })} />
              Stop here: of the rules with this ticked, only the first that matches sends
            </label>
          </div>
        ) : null}
        {draft.event === "deal.alerts" ? (
          <label className="flex items-start gap-2 text-sm text-fg">
            <input type="checkbox" className="mt-0.5 size-3.5 accent-accent" checked={Boolean(filters.dry_run)} onChange={(change) => patch({ filters: { ...filters, dry_run: change.target.checked } })} />
            <span>
              Dry run: write what would post to the send log below, and send nothing
              <span className="block text-xs text-fg-muted">Turn this off, with the rule on, to start posting in the chat space.</span>
            </span>
          </label>
        ) : null}
        {draft.event === "run.problem" || draft.event === "run.issues" ? (
          <div>
            <MultiSelect label="Motions" options={MOTIONS} value={filters.motions ?? []} onChange={(motions) => patch({ filters: { ...filters, motions } })} />
          </div>
        ) : null}
        {draft.event === "run.problem" ? (
          <Field label="Counts as short below" hint="A failed run always counts.">
            <Input type="number" min={0} value={filters.qualified_below ?? ""} onChange={(change) => patch({ filters: { ...filters, qualified_below: change.target.value === "" ? null : Number(change.target.value) } })} />
          </Field>
        ) : null}
        <Field label={event?.sides ? "Chat space for Sales" : "Chat space"}>
          <Select value={draft.chat_space_id ?? ""} onChange={(change) => patch({ chat_space_id: change.target.value || null })}>
            <option value="">No chat</option>
            {view.spaces.map((space) => (
              <option key={space.id} value={space.id}>
                {space.name}
              </option>
            ))}
          </Select>
        </Field>
        {event?.sides
          ? (["partner", "marketing"] as const)
              .filter((side) => !(side === "marketing" && draft.event.startsWith("lead.")))
              .map((side) => (
                <Field key={side} label={`Chat space for ${side === "partner" ? "Partnerships" : "Marketing"}`} hint="Left on the default, it posts where it always has.">
                  <Select value={bySide[side] ?? ""} onChange={(change) => patch({ chat_space_by_workspace: { ...bySide, [side]: change.target.value || null } })}>
                    <option value="">{sideDefault(side) ? `Default: ${sideDefault(side)}` : "Default"}</option>
                    {view.spaces.map((space) => (
                      <option key={space.id} value={space.id}>
                        {space.name}
                      </option>
                    ))}
                  </Select>
                </Field>
              ))
          : null}
        {!builtIn ? (
          <span className="flex items-center gap-2 text-sm text-fg">
            <Switch checked={Boolean(draft.send_email)} label="Send email" onChange={(send_email) => patch({ send_email })} /> Send email
          </span>
        ) : null}
        {!builtIn && draft.send_email ? <Audience title="Who gets the email" event={draft.event} value={draft.recipients ?? {}} onChange={(recipients) => patch({ recipients })} /> : null}
        {!builtIn && hasChat ? <Audience title="Who gets tagged in chat" event={draft.event} value={draft.tags ?? {}} onChange={(tags) => patch({ tags })} /> : null}
        {!event?.scheduled && !builtIn ? (
          <Field label="When">
            <Select value={draft.timing ?? "instant"} onChange={(change) => patch({ timing: change.target.value as RuleBody["timing"] })}>
              <option value="instant">Right away</option>
              <option value="digest">Held for a daily digest</option>
            </Select>
          </Field>
        ) : null}
        {timed ? (
          <div className="flex flex-wrap items-end gap-2">
            <Field label="At">
              <Input type="time" value={schedule.time ?? "09:00"} onChange={(change) => patch({ schedule: { ...schedule, time: change.target.value } })} className="w-28" />
            </Field>
            <TimezoneSelect label="Time zone" value={schedule.timezone ?? "UTC"} onChange={(timezone) => patch({ schedule: { ...schedule, timezone } })} />
            {event?.scheduled === "weekly" ? (
              <Select aria-label="Day" value={String(schedule.weekday ?? 0)} onChange={(change) => patch({ schedule: { ...schedule, weekday: Number(change.target.value) } })} className="h-8 w-36">
                {WEEKDAYS.map((day, index) => (
                  <option key={day} value={index}>
                    {day}
                  </option>
                ))}
              </Select>
            ) : null}
          </div>
        ) : null}
        {!builtIn ? (
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Don't repeat within (hours)" hint="The same thing twice within this long is logged, not sent. 0 repeats freely.">
              <Input type="number" min={0} value={draft.dedupe_hours ?? 0} onChange={(change) => patch({ dedupe_hours: Number(change.target.value) || 0 })} />
            </Field>
            {draft.event === HIGH_INTENT ? (
              <Field label="Remind after (hours)" hint="If nobody's acted on the alert. Empty for no reminder.">
                <Input type="number" min={1} value={draft.followup_hours ?? ""} onChange={(change) => patch({ followup_hours: change.target.value === "" ? null : Number(change.target.value) })} />
              </Field>
            ) : null}
          </div>
        ) : null}
        {!builtIn && hasChat ? (
          <Field label="Chat message" hint={tokenHelp(event)}>
            <Textarea rows={10} value={draft.chat_template ?? ""} onChange={(change) => patch({ chat_template: change.target.value })} />
          </Field>
        ) : null}
        {!builtIn && draft.send_email ? (
          <>
            <Field label="Email subject">
              <Input value={draft.email_subject ?? ""} onChange={(change) => patch({ email_subject: change.target.value })} />
            </Field>
            <Field label="Email message" hint="The CRM link becomes a button, and a line says why the reader got it.">
              <Textarea rows={10} value={draft.email_template ?? ""} onChange={(change) => patch({ email_template: change.target.value })} />
            </Field>
          </>
        ) : null}
        {isDemos ? <p className="text-sm text-fg-muted">The digest's content comes from tomorrow's meetings, as it always has.</p> : null}
        {builtIn && !isDemos ? <p className="text-sm text-fg-muted">The CRM writes this post itself. Here you choose where it goes and switch it on or off; the rule's own switch and the one in Lead automation must both be on.</p> : null}
      </div>
    </Dialog>
  );
}
