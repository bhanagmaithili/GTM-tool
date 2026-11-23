import { eventLogisticsSetSection } from "@/shared/api/generated/event-logistics/event-logistics";
import { Button } from "@/shared/ui";
import { useLogistics } from "./shared";

/** What a Not Applicable value reads as everywhere on the Logistics tab (the stored value stays `not_needed`). */
export const NOT_APPLICABLE = "Not Applicable";

/**
 * The Not Applicable control of one section. Off, it is a button over the section; on, it replaces the section's body with a note and an undo.
 * The section's rows are kept, so Undo brings everything back. A section that is Not Applicable never counts as incomplete.
 */
export function SectionNotApplicable({ eventId, section, title, off, canEdit }: { eventId: string; section: string; title: string; off: boolean; canEdit: boolean }) {
  const { busy, change } = useLogistics(eventId);
  const set = (value: boolean) => void change(() => eventLogisticsSetSection(eventId, section, { not_applicable: value }));
  if (off) {
    return (
      <div className="flex flex-wrap items-center gap-2 text-sm text-fg-muted" data-tour="event-section-na">
        <span>{title} is marked {NOT_APPLICABLE} for this event. It does not count as incomplete anywhere.</span>
        {canEdit ? <Button size="xs" variant="secondary" disabled={busy} aria-label={`Bring ${title} back`} onClick={() => set(false)}>Undo</Button> : null}
      </div>
    );
  }
  return canEdit ? (
    <div className="flex justify-end">
      <Button size="xs" variant="ghost" disabled={busy} aria-label={`Mark ${title} ${NOT_APPLICABLE}`} onClick={() => set(true)}>{NOT_APPLICABLE}</Button>
    </div>
  ) : null;
}
