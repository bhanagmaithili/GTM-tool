import { useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, Plus, X } from "lucide-react";
import { useEffect, useState } from "react";

import { getGetBeaconFactsQueryKey, saveBeaconFacts, useGetBeaconFacts } from "@/shared/api/generated/sales-library/sales-library";
import type { Fact } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDateTime } from "@/shared/lib/format";
import { Button, ErrorState, Field, Input, Select, Skeleton, Textarea, toast } from "@/shared/ui";
import type { SectionProps } from "@/features/settings/sectionProps";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

const WORDS: Record<string, string> = {
  security_compliance: "Security and compliance", deployment: "Deployment", access_model: "Access model", data_ai_handling: "Data and AI handling", company: "Company facts", nameable_clients: "Nameable clients", proof_points: "Approved proof points",
}; // prettier-ignore

/** What agents may state as fact. Anything else goes in the AE's checklist instead (spec 33.14). */
export function BeaconFactsSection({ canEdit }: SectionProps) {
  const queryClient = useQueryClient();
  const query = useGetBeaconFacts();
  const [facts, setFacts] = useState<Fact[]>([]);
  const [rate, setRate] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const view = query.data;
  useEffect(() => {
    if (view) {
      setFacts(view.facts);
      setRate(String(view.fx.GBP_USD ?? ""));
    }
  }, [view?.version]); // eslint-disable-line react-hooks/exhaustive-deps
  if (query.isLoading) return <Skeleton className="h-96" />;
  if (query.error || !view) return <ErrorState title="Beacon facts didn't load" />;
  const editable = canEdit && view.can_edit;
  const change = (index: number, patch: Partial<Fact>) => setFacts(facts.map((fact, at) => (at === index ? { ...fact, ...patch } : fact)));
  const save = async () => {
    setBusy(true);
    try {
      const fx = { ...view.fx, ...(Number(rate) > 0 ? { GBP_USD: Number(rate) } : {}) };
      queryClient.setQueryData(getGetBeaconFactsQueryKey(), await saveBeaconFacts({ facts: facts.filter((fact) => fact.claim.trim()), fx, note: note.trim() }));
      setNote("");
      toast.success("Saved as a new version");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex flex-col gap-4">
      <SettingsCard tour="facts-card" title="Approved claims" icon={<BadgeCheck aria-hidden className="size-4 text-fg-muted" />} description={`Version ${view.version}. Sent with every deal-cycle run. Anything not here goes in the AE's checklist rather than being claimed.`}>
        <div className="flex flex-col gap-3 px-4 py-3">
          {facts.length ? null : <p className="text-sm text-fg-muted">No claims yet, so agents will claim nothing about Beacon and ask the AE instead.</p>}
          {facts.map((fact, index) => (
            <div key={index} className="flex flex-col gap-2 rounded-md border border-line p-3">
              <span className="flex flex-wrap items-center gap-2">
                <Select aria-label="Category" className="w-56" value={fact.category} disabled={!editable} onChange={(event) => change(index, { category: event.target.value })}>
                  {view.categories.map((category) => (
                    <option key={category} value={category}>
                      {WORDS[category] ?? category}
                    </option>
                  ))}
                </Select>
                {editable ? (
                  <Button size="sm" variant="ghost" aria-label={`Remove claim ${index + 1}`} onClick={() => setFacts(facts.filter((_, at) => at !== index))}>
                    <X aria-hidden className="size-3.5" />
                  </Button>
                ) : null}
              </span>
              <Textarea aria-label={`Claim ${index + 1}`} rows={2} value={fact.claim} disabled={!editable} onChange={(event) => change(index, { claim: event.target.value })} />
              <Input aria-label={`Source of claim ${index + 1}`} placeholder="Source" value={fact.source ?? ""} disabled={!editable} onChange={(event) => change(index, { source: event.target.value })} />
            </div>
          ))}
          {editable ? (
            <div>
              <Button size="sm" data-tour="facts-add" onClick={() => setFacts([...facts, { category: view.categories[0], claim: "", source: "" }])}>
                <Plus aria-hidden className="size-3.5" /> Add a claim
              </Button>
            </div>
          ) : null}
          <Field label="GBP to USD" hint="ROI models are in US dollars, and agents convert with this.">
            <Input aria-label="GBP to USD" className="w-32" inputMode="decimal" value={rate} disabled={!editable} onChange={(event) => setRate(event.target.value)} />
          </Field>
          {editable ? (
            <span className="flex flex-wrap items-end gap-2">
              <Field label="What changed" className="min-w-0 flex-1 basis-56">
                <Input data-tour="facts-note" value={note} onChange={(event) => setNote(event.target.value)} />
              </Field>
              <Button variant="primary" disabled={busy || !note.trim()} onClick={() => void save()}>
                Save as a new version
              </Button>
            </span>
          ) : null}
        </div>
      </SettingsCard>
      <SettingsCard title="Versions">
        <ul className="divide-y divide-line-subtle text-sm">
          {view.versions.map((row) => (
            <li key={row.version} className="break-words px-4 py-2 text-fg">
              Version {row.version}: {row.note ?? "No note"}
              <span className="block text-xs text-fg-muted">
                {row.count} claims{row.by ? `, ${row.by.name}` : ""}
                {row.at ? `, ${formatDateTime(row.at)}` : ""}
              </span>
            </li>
          ))}
        </ul>
      </SettingsCard>
    </div>
  );
}
