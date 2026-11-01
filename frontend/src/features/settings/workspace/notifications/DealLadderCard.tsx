import { useQueryClient } from "@tanstack/react-query";
import { BellRing } from "lucide-react";
import { useEffect, useState } from "react";

import { getGetDealCycleSettingsQueryKey, saveDealCycleSettings, useGetDealCycleSettings } from "@/shared/api/generated/deal-cycle/deal-cycle";
import { isApiError } from "@/shared/api/http";
import { Button, Field, Input, toast } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

const STEPS = ["AE, first reminder", "AE, second reminder", "AE, last reminder", "John", "Rakesh"];

/** When a stuck item reaches who, in business days (spec 33.8), and who looks at pricing (spec 33.3). */
export function DealLadderCard({ editable }: { editable: boolean }) {
  const queryClient = useQueryClient();
  const { data } = useGetDealCycleSettings();
  const [ladder, setLadder] = useState<number[]>([]);
  const [john, setJohn] = useState("");
  const [rakesh, setRakesh] = useState("");
  const [approvers, setApprovers] = useState("");
  const [editors, setEditors] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (data) {
      setLadder(data.ladder);
      setJohn(data.john_email ?? "");
      setRakesh(data.rakesh_email ?? "");
      setApprovers(data.pricing_approvers.join(", "));
      setEditors(data.document_editors.join(", "));
    }
  }, [data]);
  if (!data) return null;
  const canSave = editable && data.can_edit;
  const save = async () => {
    setBusy(true);
    try {
      const saved = await saveDealCycleSettings({ ladder, john_email: john || null, rakesh_email: rakesh || null, pricing_approvers: approvers.split(",").map((item) => item.trim()).filter(Boolean), document_editors: editors.split(",").map((item) => item.trim()).filter(Boolean) });
      queryClient.setQueryData(getGetDealCycleSettingsQueryKey(), saved);
      toast.success("Saved");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setBusy(false);
    }
  };
  return (
    <SettingsCard tour="deal-ladder" title="Deal cycle reminders" icon={<BellRing aria-hidden className="size-4 text-fg-muted" />} description="Business days with no action on a draft, a decision, notes, a commitment or a deal nobody on our side is acting on. Any action resets its clock.">
      <div className="flex flex-col gap-3 px-4 py-3">
        <div className="flex flex-wrap gap-3">
          {STEPS.map((label, index) => (
            <Field key={label} label={label} className="w-32">
              <Input aria-label={`Business days: ${label}`} inputMode="numeric" value={ladder[index] ?? ""} disabled={!canSave} onChange={(event) => setLadder(ladder.map((day, at) => (at === index ? Number(event.target.value.replace(/\D/g, "")) : day)))} />
            </Field>
          ))}
        </div>
        <div className="flex flex-wrap gap-3">
          <Field label="John's email" className="min-w-0 flex-1 basis-48">
            <Input value={john} disabled={!canSave} onChange={(event) => setJohn(event.target.value)} />
          </Field>
          <Field label="Rakesh's email" className="min-w-0 flex-1 basis-48">
            <Input value={rakesh} disabled={!canSave} onChange={(event) => setRakesh(event.target.value)} />
          </Field>
        </div>
        <Field label="Who approves pricing, in order" hint="A draft or document with pricing, discounts or commercial terms waits for these. The first looks first, and the last gives the final approval. Separate with commas.">
          <Input value={approvers} disabled={!canSave} onChange={(event) => setApprovers(event.target.value)} />
        </Field>
        <Field label="Who can edit deal folders" hint="Given edit access to each new deal folder in the AE's Drive, so the files survive staff changes. Separate with commas.">
          <Input value={editors} disabled={!canSave} onChange={(event) => setEditors(event.target.value)} />
        </Field>
        {canSave ? (
          <span className="flex justify-end">
            <Button size="sm" variant="primary" disabled={busy} onClick={() => void save()}>
              Save
            </Button>
          </span>
        ) : null}
      </div>
    </SettingsCard>
  );
}
