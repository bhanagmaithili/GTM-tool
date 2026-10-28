import type { MailboxState, PersonMailboxesState } from "@/shared/api/generated/model";
import type { TagColor } from "@/shared/ui";

const MAILBOX: Record<MailboxState, { label: string; tone: TagColor; hint: string }> = {
  connected: { label: "Syncing", tone: "green", hint: "Email and meetings come in every few minutes." },
  catching_up: { label: "Catching up", tone: "blue", hint: "Recent mail is in; the last 90 days are still coming in." },
  starting: { label: "Starting", tone: "blue", hint: "The first sync hasn't run yet." },
  behind: { label: "Behind", tone: "amber", hint: "No sync for over an hour. It usually catches up on its own; if not, sync now or reconnect." },
  reconnect: { label: "Reconnect", tone: "red", hint: "Google stopped accepting the connection. Reconnect to resume syncing." },
  error: { label: "Failing", tone: "red", hint: "The last sync failed. Reconnecting usually fixes it." },
  disconnected: { label: "Disconnected", tone: "gray", hint: "Not synced. Connect it again to bring its email in." },
};

const PERSON: Record<PersonMailboxesState, { label: string; tone: TagColor }> = {
  ok: { label: "Connected", tone: "green" },
  attention: { label: "Needs attention", tone: "red" },
  none: { label: "Not connected", tone: "gray" },
};

/** How a mailbox is syncing, as a tag and one line on what to do. */
export const mailboxState = (state: MailboxState) => MAILBOX[state];

/** A person's mailboxes, summed up as one tag. */
export const personState = (state: PersonMailboxesState) => PERSON[state];
