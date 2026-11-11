import { useState } from "react";

import { ignoreDealDocument, ignoreDealDraft, snoozeDealDocument, snoozeDealDraft } from "@/shared/api/generated/deal-cycle/deal-cycle";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Field, Input, Textarea, toast } from "@/shared/ui";

export type SetAside = "ignore" | "snooze";

/** The quick reasons to ignore a nudge; "Other" needs words. Ignored nudges are listed for the rep and for admins, so the reason is read. */
export const IGNORE_REASONS = ["Already handled outside the CRM", "Not relevant", "Deal is dead", "Wrong owner", "Other"] as const;

const pad = (value: number) => String(value).padStart(2, "0");

/** Tomorrow's date as the date box wants it, in the rep's own day. */
function tomorrow(): string {
  const next = new Date(Date.now() + 86_400_000);
  return `${next.getFullYear()}-${pad(next.getMonth() + 1)}-${pad(next.getDate())}`;
}

/** The morning of the picked day, in the rep's own clock: when the card is back on the tab. */
function morningOf(day: string): string {
  const [year, month, date] = day.split("-").map(Number);
  return new Date(year, month - 1, date, 8, 0, 0).toISOString();
}

/** Ignore (a reason, required: the card leaves for good) or Snooze (a day, and a remark if they want one: it comes back then). */
export function SetAsideDialog({ cardId, isDoc, kind, onClose, onDone }: { cardId: string; isDoc: boolean; kind: SetAside; onClose: () => void; onDone: () => void }) {
  const [choice, setChoice] = useState<string>("");
  const [reason, setReason] = useState("");
  const [until, setUntil] = useState("");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const ignoring = kind === "ignore";
  const ready = ignoring ? Boolean(choice) && (choice !== "Other" || Boolean(reason.trim())) : Boolean(until);
  const said = choice === "Other" ? reason.trim() : [choice, reason.trim()].filter(Boolean).join(": ");
  const save = async () => {
    setSaving(true);
    try {
      if (ignoring) await (isDoc ? ignoreDealDocument : ignoreDealDraft)(cardId, { reason: said });
      else await (isDoc ? snoozeDealDocument : snoozeDealDraft)(cardId, { until: morningOf(until), note: note.trim() || null });
      toast.success(ignoring ? "Ignored" : "Snoozed. It comes back on that day.");
      onDone();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setSaving(false);
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={ignoring ? "Ignore this" : "Snooze this"}
      description={ignoring ? "It leaves the Deal cycle tab and does not come back." : "It leaves the tab and comes back on the day you pick."}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={saving || !ready} onClick={() => void save()}>
            {ignoring ? "Ignore" : "Snooze"}
          </Button>
        </>
      }
    >
      {ignoring ? (
        <div className="flex flex-col gap-3">
          <Field label="Why are you ignoring it?">
            <div role="radiogroup" aria-label="Why are you ignoring it?" className="flex flex-col gap-1.5">
              {IGNORE_REASONS.map((option) => (
                <label key={option} className="flex items-center gap-2 text-sm text-fg">
                  <input type="radio" name="ignore-reason" checked={choice === option} onChange={() => setChoice(option)} />
                  {option}
                </label>
              ))}
            </div>
          </Field>
          <Field label={choice === "Other" ? "Say why" : "Anything to add (optional)"}>
            <Textarea rows={2} value={reason} onChange={(event) => setReason(event.target.value)} />
          </Field>
        </div>
      ) : (
        <div className="flex flex-col gap-3">
          <Field label="Bring it back on">
            <Input type="date" min={tomorrow()} value={until} onChange={(event) => setUntil(event.target.value)} />
          </Field>
          <Field label="Remarks (optional)">
            <Textarea rows={3} value={note} onChange={(event) => setNote(event.target.value)} />
          </Field>
        </div>
      )}
    </Dialog>
  );
}
