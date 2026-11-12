import { useId } from "react";

import type { OneOffFrom } from "@/shared/api/generated/model";
import { Select, Tag } from "@/shared/ui";

/** Top right of the email box on a prospect: the rep's own mailbox (the default), or one of their outreach inboxes and aliases that can send today (Rakesh, 12 Nov). */
export function FromPick({ own, choices, value, onChange, disabled }: { own: string | null; choices: OneOffFrom[]; value: string | null; onChange: (inboxId: string | null) => void; disabled?: boolean }) {
  const id = useId(); // the box draws its corner twice, for wide and narrow screens
  return (
    <div data-tour="one-off-from" className="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-1 text-xs sm:justify-end">
      <label htmlFor={id} className="text-fg-muted">
        Sending from
      </label>
      <Select id={id} className="h-7 w-auto max-w-full min-w-0 text-xs sm:text-xs" disabled={disabled} value={value ?? ""} onChange={(event) => onChange(event.target.value || null)}>
        <option value="">{own ?? "Your own mailbox"} (your own email)</option>
        {choices.map((choice) => (
          <option key={choice.inbox_id} value={choice.inbox_id} disabled={!choice.usable}>
            {choice.email} ({choice.usable ? `${choice.left_today} left today` : "today's limit used up"})
          </option>
        ))}
      </Select>
      <Tag color={value ? "amber" : "green"}>{value ? "Outreach inbox" : "Own email"}</Tag>
    </div>
  );
}
