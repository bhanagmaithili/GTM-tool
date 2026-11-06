import { Clock } from "lucide-react";
import { useEffect, useState } from "react";

import type { SendSlots } from "@/shared/api/generated/model";
import { getSendSlots } from "@/shared/api/generated/outreach/outreach";
import { Button, Dialog, Field, Input } from "@/shared/ui";

const MIN_MINUTES = 5;
const MAX_DAYS = 90;
/** The browser's own clock and zone, which is the rep's: the same one Review & send reads times in. */
const ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;

const pad = (value: number) => String(value).padStart(2, "0");
/** A datetime-local value, in the rep's own time. */
const local = (date: Date) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;

const zoneName = (zone: string) => zone.split("/").pop()?.replace(/_/g, " ") ?? zone;

/** A picked time on the other person's clock, so both are in front of the rep. */
export function theirClock(value: string, zone: string | null | undefined): string | null {
  const at = value ? new Date(value) : null;
  if (!at || Number.isNaN(at.getTime()) || !zone) return null;
  try {
    return `${new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: zone }).format(at)} their time (${zoneName(zone)})`;
  } catch {
    return null;
  }
}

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
export function SendLater({ disabled, onPick, tour, draftId, theirZone }: { disabled?: boolean; onPick: (at: Date) => Promise<boolean | void>; tour?: string; draftId?: string; theirZone?: string | null }) {
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [slots, setSlots] = useState<SendSlots | null>(null);
  // A few times inside their working hours, on days the rep's inboxes have room. The rep can still pick any time of their own.
  useEffect(() => {
    if (!open || !draftId) return;
    let live = true;
    getSendSlots(draftId, { tz: ZONE }).then((found) => live && setSlots(found), () => undefined);
    return () => {
      live = false;
    };
  }, [open, draftId]);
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
          {slots?.slots.length ? (
            <div className="mb-3 flex flex-col gap-1.5" data-tour="send-later-slots">
              <p className="text-sm font-medium text-fg">Suggested, inside their working hours{slots.their_zone_is_a_guess ? " (their zone is a guess)" : ""}</p>
              {slots.slots.map((slot) => (
                <Button key={slot.at} size="sm" variant="secondary" className="justify-start" onClick={() => setValue(local(new Date(slot.at)))}>
                  {slot.their} their time · {slot.yours} yours
                </Button>
              ))}
            </div>
          ) : null}
          {slots?.notes.map((note) => (
            <p key={note} className="mb-2 text-sm text-warning">{note}</p>
          ))}
          <Field label="Send on" hint={problem ?? theirClock(value, slots?.their_zone ?? theirZone) ?? undefined}>
            <Input type="datetime-local" aria-label="Send on" min={local(new Date(Date.now() + MIN_MINUTES * 60_000))} value={value} onChange={(event) => setValue(event.target.value)} />
          </Field>
        </Dialog>
      ) : null}
    </>
  );
}
