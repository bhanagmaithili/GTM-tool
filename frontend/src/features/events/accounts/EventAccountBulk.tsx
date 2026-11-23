import { useState } from "react";

import { setEventAccountOwners } from "@/shared/api/generated/event-accounts/event-accounts";
import type { TeamMember } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Button, PersonPicker, Popover, PopoverContent, PopoverTrigger, toast } from "@/shared/ui";

const AT_A_TIME = 8;
type Slot = "ae" | "sdr";

/**
 * Assign an AE or an SDR to the ticked companies, with the endpoint the row's own pickers use (it changes this event's list only, never the account's own
 * owners). Eight at a time; any that fail are counted and left ticked so they can be tried again.
 */
export function EventAccountBulk({ eventId, rows, team, onDone }: { eventId: string; rows: string[]; team: TeamMember[]; onDone: (failed: string[]) => void }) {
  const [open, setOpen] = useState<Slot | null>(null);
  const [busy, setBusy] = useState<Slot | null>(null);
  const assign = async (slot: Slot, userId: string | null) => {
    setOpen(null);
    setBusy(slot);
    const failed: string[] = [];
    for (let at = 0; at < rows.length; at += AT_A_TIME) {
      const batch = rows.slice(at, at + AT_A_TIME);
      const results = await Promise.allSettled(batch.map((row) => setEventAccountOwners(eventId, row, slot === "ae" ? { set_ae: true, ae_id: userId } : { set_sdr: true, sdr_id: userId })));
      results.forEach((result, index) => result.status === "rejected" && failed.push(batch[index]));
    }
    setBusy(null);
    const done = rows.length - failed.length;
    const word = slot === "ae" ? "AE" : "SDR";
    if (done) toast.success(`${word} ${userId ? "set" : "cleared"} on ${formatNumber(done)} compan${done === 1 ? "y" : "ies"}`);
    if (failed.length) toast.error(`${formatNumber(failed.length)} didn't save and ${failed.length === 1 ? "is" : "are"} still ticked.`);
    onDone(failed);
  };
  return (
    <div role="toolbar" aria-label="Bulk actions" className="flex flex-wrap items-center gap-2">
      <span className="text-sm font-medium tabular-nums">{formatNumber(rows.length)} ticked</span>
      {(["ae", "sdr"] as const).map((slot) => (
        <Popover key={slot} open={open === slot} onOpenChange={(next) => setOpen(next ? slot : null)}>
          <PopoverTrigger asChild>
            <Button size="sm" loading={busy === slot}>{slot === "ae" ? "Assign AE" : "Assign SDR"}</Button>
          </PopoverTrigger>
          <PopoverContent side="bottom" className="w-60">
            <PersonPicker people={team} preferRole={slot} onPick={(userId) => void assign(slot, userId)} />
          </PopoverContent>
        </Popover>
      ))}
    </div>
  );
}
