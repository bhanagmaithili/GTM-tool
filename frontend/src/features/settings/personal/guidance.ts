import type { PersonalSync } from "@/shared/api/legacyIntegrations";
import type { TagColor } from "@/shared/ui";

/** What the connection needs from you right now, in one sentence. */
export function guidance(sync: PersonalSync | undefined, syncing: boolean): { tone: TagColor; label: string; next: string } {
  if (!sync?.connected) return { tone: "gray", label: "Not connected", next: "Connect your Gmail so the emails you send and the meetings on your calendar log themselves." };
  if (/invalid_grant|revoked|expired/i.test(sync.last_error ?? ""))
    return { tone: "red", label: "Sign-in expired", next: "Google stopped accepting the connection. Reconnect to resume syncing." };
  if (!sync.has_calendar_scope) return { tone: "amber", label: "Calendar permission missing", next: "Email syncs, but meetings don't. Reconnect once and allow calendar access." };
  if (syncing || !sync.last_sync_epoch) return { tone: "blue", label: "Syncing…", next: "The first scan is running. Emails and meetings appear as it goes." };
  if (!sync.backfill_completed) return { tone: "blue", label: "Catching up", next: "Recent mail is in; the last 90 days are still coming in." };
  return { tone: "green", label: "Connected", next: "Email and calendar sync on their own; we check every 10 minutes." };
}
