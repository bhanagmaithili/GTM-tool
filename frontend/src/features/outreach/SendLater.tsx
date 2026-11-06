import { Clock } from "lucide-react";
import { useState } from "react";

import { Button, Dialog, Field, Input } from "@/shared/ui";

const MIN_MINUTES = 5;
const MAX_DAYS = 90;
/** The browser's own clock and zone, which is the rep's: the same one Review & send reads times in. */
const ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;

const pad = (value: number) => String(value).padStart(2, "0");
/** A datetime-local value, in the rep's own time. */
const local = (date: Date) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;

/** Why a picked time can't be used, in the rep's words, or null. */
export function whyNot(value: string, now: Date = new Date()): string | null {
  const at = value ? new Date(value) : null;
  if (!at || Number.isNaN(at.getTime())) return "Pick a date and time.";
  if (at.getTime() < now.getTime() + MIN_MINUTES * 60_000) return `Pick a time at least ${MIN_MINUTES} minutes from now, or approve it to send as soon as it can.`;
  if (at.getTime() > now.getTime() + MAX_DAYS * 86_400_000) return `Pick a time within the next ${MAX_DAYS} days.`;
  return null;
}

/**
 * Send later (Rakesh, 6 Nov 2026): approve an email for a time the rep picks, in their own timezone. It goes then or after, inside their inbox limits and hours, and every check
 * still runs when it's due. A rep's click is still the only thing that sends anything.
 */
export function SendLater({ disabled, onPick, tour }: { disabled?: boolean; onPick: (at: Date) => Promise<boolean | void>; tour?: string }) {
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const problem = value ? whyNot(value) : null;
  const go = async () => {
    setBusy(true);
    try {
      if ((await onPick(new Date(value))) !== false) setOpen(false);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button size="sm" data-tour={tour} disabled={disabled} onClick={() => setOpen(true)}>
        <Clock aria-hidden className="size-3.5" /> Send later
      </Button>
      {open ? (
        <Dialog
          open
          onOpenChange={(next) => !next && !busy && setOpen(false)}
          title="Send later"
          description={`It goes at this time or after, inside your inbox limits and hours. Every check still runs when it's due. Times are in your timezone (${ZONE}).`}
          footer={
            <>
              <Button variant="ghost" disabled={busy} onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button variant="primary" loading={busy} disabled={!value || Boolean(whyNot(value))} onClick={() => void go()}>
                Approve for then
              </Button>
            </>
          }
        >
          <Field label="Send on" hint={problem ?? undefined}>
            <Input type="datetime-local" aria-label="Send on" min={local(new Date(Date.now() + MIN_MINUTES * 60_000))} value={value} onChange={(event) => setValue(event.target.value)} />
          </Field>
        </Dialog>
      ) : null}
    </>
  );
}
