import type { OutreachSettingsChange, OutreachSettingsView } from "@/shared/api/generated/model";

export type Field = keyof OutreachSettingsChange;
/** Each card's own fields: its Unsaved changes, Save and Discard cover these and nothing else. */
export const CARD_FIELDS = {
  campaigns: ["default_sequence_id", "ps_line", "late_stages"],
  sending: ["window_start", "window_end", "new_per_day", "send_now_outside_hours", "email_checks_per_day"],
  inboxes: ["domains", "inbox_cap", "alias_mailbox_cap", "ramp_week_1", "ramp_week_2", "bounce_pause_rate", "bounce_min_sends"],
} satisfies Record<string, Field[]>;

/** Only what was edited among ``fields``: a save never writes, or pins to today's default, a value nobody touched (a cap, the ramp). */
export function changedFields(saved: OutreachSettingsView, draft: OutreachSettingsView, fields: readonly Field[]): OutreachSettingsChange {
  const changed: Record<string, unknown> = {};
  for (const key of fields) {
    // Empty and missing read the same, so "New people a day" left empty isn't a change.
    if (JSON.stringify(draft[key] ?? null) !== JSON.stringify(saved[key] ?? null)) changed[key] = draft[key];
  }
  return changed as OutreachSettingsChange;
}
