import type { MemberPresence } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";

export type PresenceState = MemberPresence["state"];

export const PRESENCE: Record<PresenceState, { label: string; dot: string }> = {
  active: { label: "Active now", dot: "bg-success" },
  idle: { label: "Idle", dot: "bg-warning" },
  inactive: { label: "Inactive", dot: "bg-fg-subtle" },
  never: { label: "Not seen yet", dot: "bg-line" },
};

/** "Active now" · "Idle for 12 min" · "Inactive, last seen 3 days ago" · "Not seen yet". */
export function presenceText(p: MemberPresence, now: Date): string {
  if (p.state === "idle" && p.last_active_at) return `Idle, last did something ${formatRelative(p.last_active_at, now)}`;
  if (p.state === "inactive" && p.last_seen_at) return `Inactive, last in ${formatRelative(p.last_seen_at, now)}`;
  return PRESENCE[p.state].label;
}
