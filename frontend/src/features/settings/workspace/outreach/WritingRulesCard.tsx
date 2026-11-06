import { useQueryClient } from "@tanstack/react-query";
import { SpellCheck } from "lucide-react";
import { useState } from "react";

import { getGetWritingRulesQueryKey, saveWritingRules, useGetWritingRules } from "@/shared/api/generated/outreach/outreach";
import { isApiError } from "@/shared/api/http";
import { ErrorState, Skeleton, Switch, Textarea, toast } from "@/shared/ui";
import { NumberField } from "@/features/settings/ui/fields";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { useDraft } from "@/features/settings/useDraft";

const KINDS = [
  ["linkedin_connect", "LinkedIn connection note"],
  ["linkedin_message", "LinkedIn message"],
  ["email", "Email"],
] as const;
const RULES_ONE_PER_LINE = "One per line.";
const clean = (lines: string[]) => lines.map((line) => line.trim()).filter(Boolean); // prettier-ignore

/** How agents' drafts are held to Beacon's writing rules: the banned lists, the word limits, a rewrite switch, and how often each rule is broken. */
export function WritingRulesCard({ canEdit }: { canEdit: boolean }) {
  const queryClient = useQueryClient();
  const query = useGetWritingRules();
  const { draft, patch } = useDraft(query.data);
  const [saving, setSaving] = useState(false);
  if (query.isLoading) return <Skeleton className="h-64" />;
  if (query.error || !query.data || !draft) return <ErrorState title="Writing rules didn't load" />;
  const view = query.data;
  const editable = canEdit && view.can_edit;
  const dirty = JSON.stringify([clean(draft.phrases), clean(draft.openers), draft.caps, draft.partner_caps, draft.partner_tone.trim(), draft.retry]) !== JSON.stringify([view.phrases, view.openers, view.caps, view.partner_caps, view.partner_tone, view.retry]);
  const save = async () => {
    setSaving(true);
    try {
      queryClient.setQueryData(getGetWritingRulesQueryKey(), await saveWritingRules({ phrases: clean(draft.phrases), openers: clean(draft.openers), caps: draft.caps, partner_caps: draft.partner_caps, partner_tone: draft.partner_tone.trim() || undefined, retry: draft.retry }));
      toast.success("Writing rules saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't save that");
    } finally {
      setSaving(false);
    }
  };
  return (
    <SettingsCard
      tour="writing-rules-card"
      title="Writing rules"
      icon={<SpellCheck aria-hidden className="size-4 text-fg-muted" />}
      description="What a draft an agent writes is checked for. A broken rule is marked on the card for the rep and never stops a send. Words a rep has edited aren't checked."
      save={editable ? { dirty, saving, onSave: () => void save(), onDiscard: () => patch({ phrases: view.phrases, openers: view.openers, caps: view.caps, partner_caps: view.partner_caps, partner_tone: view.partner_tone, retry: view.retry }) } : undefined}
      readOnlyNote={editable ? undefined : "Only an admin can change these."}
    >
      <SettingRow label="Banned words and phrases" description={`Buzzwords. ${RULES_ONE_PER_LINE}`}>
        <Textarea aria-label="Banned words and phrases" rows={6} disabled={!editable} value={draft.phrases.join("\n")} onChange={(event) => patch({ phrases: event.target.value.split("\n") })} className="w-full sm:w-80" />
      </SettingRow>
      <SettingRow label="Stock openers and closers" description={`Lines every cold email opens or ends with. ${RULES_ONE_PER_LINE}`}>
        <Textarea aria-label="Stock openers and closers" rows={6} disabled={!editable} value={draft.openers.join("\n")} onChange={(event) => patch({ openers: event.target.value.split("\n") })} className="w-full sm:w-80" />
      </SettingRow>
      {KINDS.map(([kind, label]) => (
        <SettingRow key={kind} label={`Word limit: ${label}`}>
          <NumberField label={`Word limit: ${label}`} value={draft.caps[kind] ?? view.default_caps[kind]} min={10} max={500} unit="words" disabled={!editable} onChange={(words) => patch({ caps: { ...draft.caps, [kind]: words } })} />
        </SettingRow>
      ))}
      {KINDS.map(([kind, label]) => (
        <SettingRow key={`partner-${kind}`} label={`Partnerships word limit: ${label}`} description={kind === "linkedin_connect" ? "Partnerships' own limits. They start the same as Sales'." : undefined}>
          <NumberField label={`Partnerships word limit: ${label}`} value={draft.partner_caps[kind] ?? view.default_caps[kind]} min={10} max={500} unit="words" disabled={!editable} onChange={(words) => patch({ partner_caps: { ...draft.partner_caps, [kind]: words } })} />
        </SettingRow>
      ))}
      <SettingRow label="Partnerships tone" description="Given to the agent for Partnerships drafts, on top of the shared rules. Peer to peer, not a pitch.">
        <div data-tour="writing-rules-partner">
          <Textarea aria-label="Partnerships tone" rows={3} maxLength={400} disabled={!editable} value={draft.partner_tone} onChange={(event) => patch({ partner_tone: event.target.value })} className="w-full sm:w-80" />
        </div>
      </SettingRow>
      <SettingRow label="Rewrite once" description="When a draft breaks a rule, send it back to the agent one time with what to avoid. Each rewrite uses agent credits, so it starts off.">
        <div data-tour="writing-rules-retry">
          <Switch checked={draft.retry} disabled={!editable} label={draft.retry ? "On" : "Off"} onChange={(retry) => patch({ retry })} />
        </div>
      </SettingRow>
      <div className="px-4 py-3" data-tour="writing-rules-counts">
        <h3 className="text-sm font-medium text-fg">Broken in the last {view.days} days</h3>
        {view.counts.length === 0 ? (
          <p className="mt-1 text-sm text-fg-muted">Nothing yet.</p>
        ) : (
          <ul className="mt-1 flex flex-col gap-0.5 text-sm text-fg-muted">
            {view.counts.map((row) => (
              <li key={`${row.message_type}-${row.rule}`}>
                {KINDS.find(([kind]) => kind === row.message_type)?.[1] ?? row.message_type}: {row.label}, {row.count}
              </li>
            ))}
          </ul>
        )}
      </div>
    </SettingsCard>
  );
}
