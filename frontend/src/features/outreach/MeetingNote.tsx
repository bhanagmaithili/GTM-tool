import { CalendarClock } from "lucide-react";

import type { DraftCard } from "@/shared/api/generated/model";
import { formatDate, formatDateTime } from "@/shared/lib/format";
import { PauseCampaignButton } from "./PauseCampaignButton";

/** Someone else at the account has a meeting booked, or just missed one. A note only: the rep pauses by hand if they'd rather wait. */
export function MeetingNote({ card, readOnly, onChanged }: { card: DraftCard; readOnly: boolean; onChanged: () => void }) {
  const note = card.meeting_note;
  if (!note) return null;
  const who = note.with_name ? ` with ${note.with_name}` : "";
  const more = note.more ? ` +${note.more} more` : "";
  const text =
    note.kind === "booked"
      ? `Meeting booked at ${note.account}${who}, ${formatDateTime(note.at)}${more}. Pause this campaign until then if you'd rather wait.`
      : `${note.kind === "no_show" ? "No-show" : "Cancelled"} on ${formatDate(note.at)}${who} at ${note.account}${more}.`;
  return (
    <div data-tour="draft-meeting-note" className="flex flex-wrap items-center gap-2 rounded-md bg-surface-raised px-2.5 py-1.5 text-xs text-fg-muted">
      <CalendarClock aria-hidden className="size-3.5 shrink-0" />
      <span className="min-w-0 flex-1 break-words">{text}</span>
      {note.kind === "booked" && !readOnly && card.status !== "sent" ? (
        <PauseCampaignButton enrollmentId={card.enrollment_id} name={card.contact.name} account={card.account ? { id: card.account.id, name: card.account.name } : undefined} onChanged={onChanged} />
      ) : null}
    </div>
  );
}
