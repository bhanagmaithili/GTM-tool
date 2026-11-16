import { useQueryClient } from "@tanstack/react-query";
import { Workflow } from "lucide-react";
import { useEffect, useState } from "react";

import { getGetSequenceRulesQueryKey, saveSequenceRules, useGetSequenceRules } from "@/shared/api/generated/intake/intake";
import type { SequenceRule } from "@/shared/api/generated/model";
import { useListSequences } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { Button, Select, Switch, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";

/** What the flow can tell about a lead. A content download is stored as the ad_content type, which is what the flow reads. */
const TYPES: { type: NonNullable<SequenceRule["lead_type"]>; label: string; hint: string }[] = [
  { type: "demo_request", label: "Demo request", hint: "Asked for a demo, a trial or pricing." },
  { type: "contact_sales", label: "Contact sales", hint: "Filled in a contact-sales form." },
  { type: "ad_content", label: "Content download", hint: "An ebook, report or ad form." },
  { type: "event", label: "Event", hint: "A webinar, booth scan or event list." },
];

/** A rule this card owns: it names a lead type and nothing else, so it matches every lead of that type. Anything more specific is left alone. */
const isPerType = (rule: SequenceRule) =>
  Boolean(rule.lead_type) && !rule.motion && !rule.workspace && !rule.key_id && !(rule.channel_prefix ?? "").trim() && !(rule.form_contains ?? "").trim();

type Pick = { sequence_id: string; active: boolean };

/** Which sequence an assigned marketing lead joins, by its type (admins). Nothing is enrolled until the sequence switch is on and the sequence is published. */
export function LeadSequenceRulesCard() {
  const queryClient = useQueryClient();
  const rules = useGetSequenceRules({ query: { retry: false } });
  const sequences = useListSequences({ scope: "all" }, { query: { retry: false } });
  const [picks, setPicks] = useState<Record<string, Pick>>({});
  const [busy, setBusy] = useState(false);
  const loaded = rules.data?.rules;

  useEffect(() => {
    if (!loaded) return;
    const next: Record<string, Pick> = {};
    for (const rule of loaded) {
      if (isPerType(rule) && rule.lead_type && !next[rule.lead_type]) next[rule.lead_type] = { sequence_id: rule.sequence_id, active: rule.active ?? true };
    }
    setPicks(next);
  }, [loaded]);

  if (!loaded) return null;
  const options = (sequences.data ?? []).filter((one) => one.reviewed && one.audience === "inbound" && one.status === "active" && !one.closed_to_new);
  const kept = loaded.filter((rule) => !isPerType(rule));
  const find = (id: string) => (sequences.data ?? []).find((one) => one.id === id);

  const save = async () => {
    setBusy(true);
    try {
      const perType: SequenceRule[] = TYPES.filter(({ type }) => picks[type]?.sequence_id).map(({ type, label }) => ({
        name: label,
        lead_type: type,
        sequence_id: picks[type].sequence_id,
        active: picks[type].active,
      }));
      // The more specific rules keep their order and come first, so a specific one still beats the general rule for its type.
      queryClient.setQueryData(getGetSequenceRulesQueryKey(), await saveSequenceRules({ rules: [...kept, ...perType] }));
      toast.success("Saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setBusy(false);
    }
  };

  return (
    <SettingsCard
      title="Marketing sequences by lead type"
      icon={<Workflow aria-hidden className="size-4 text-fg-muted" />}
      description="When a marketing lead is given an SDR, its person joins the sequence you pick for its type. Only Review and send sequences can be picked: every step lands in the SDR's Review as a draft, and nothing sends by itself. Only published inbound ones are listed (a sequence's Who it is for), and nothing starts until the sequence switch above is on."
    >
      {TYPES.map(({ type, label, hint }) => {
        const pick = picks[type];
        const chosen = pick ? find(pick.sequence_id) : undefined;
        const unusable = chosen && chosen.status !== "active" ? `${chosen.name} is ${chosen.status_label.toLowerCase()}, so nobody is enrolled yet.` : null;
        return (
          <SettingRow key={type} label={label} description={unusable ?? hint}>
            <div className="flex flex-wrap items-center gap-2">
              <Select
                aria-label={`${label} sequence`}
                value={pick?.sequence_id ?? ""}
                disabled={busy}
                onChange={(event) => setPicks((current) => ({ ...current, [type]: { sequence_id: event.target.value, active: current[type]?.active ?? true } }))}
              >
                <option value="">No sequence</option>
                {pick && chosen && !options.some((one) => one.id === chosen.id) ? <option value={chosen.id}>{chosen.name} ({chosen.reviewed ? `${chosen.status_label}, not live` : "not Review and send"})</option> : null}
                {options.map((one) => (
                  <option key={one.id} value={one.id}>
                    {one.name}
                  </option>
                ))}
              </Select>
              <Switch
                label={`${label} rule on`}
                checked={pick?.active ?? false}
                disabled={busy || !pick?.sequence_id}
                onChange={(on) => setPicks((current) => ({ ...current, [type]: { ...current[type], active: on } }))}
              />
            </div>
          </SettingRow>
        );
      })}
      <SettingRow label="Partnership" description="Partnership leads are not enrolled in a sequence until Rakesh decides. They wait in the Partnerships inbox.">
        <span className="text-xs text-fg-subtle">Held</span>
      </SettingRow>
      {kept.length ? <p className="px-4 pt-3 text-xs text-fg-subtle">{kept.length === 1 ? "1 other rule" : `${kept.length} other rules`} (narrower than a lead type) {kept.length === 1 ? "is" : "are"} kept as set and checked first.</p> : null}
      <div className="flex justify-end px-4 py-3">
        <Button variant="primary" disabled={busy} onClick={() => void save()}>
          {busy ? "Saving…" : "Save sequences"}
        </Button>
      </div>
    </SettingsCard>
  );
}
