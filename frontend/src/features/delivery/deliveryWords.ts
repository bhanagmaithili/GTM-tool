import { clockTime, goesOut } from "@/features/outreach/goesOut";

export const STATE_LABELS: Record<string, string> = {
  needs_review: "Needs review", queued: "Queued", sending: "Sending", sent: "Sent", done_by_hand: "Done by hand", retrying: "Retrying", needs_you: "Needs you", bounced: "Bounced", skipped: "Skipped",
}; // prettier-ignore

export const STATE_COLORS: Record<string, "gray" | "blue" | "green" | "red" | "amber"> = {
  needs_review: "gray", queued: "gray", sending: "blue", sent: "green", done_by_hand: "green", retrying: "amber", needs_you: "red", bounced: "red", skipped: "gray",
}; // prettier-ignore

interface Line {
  state?: string | null;
  channel: string;
  reason?: string | null;
  at?: string | null;
  next_attempt_at?: string | null;
  attempt?: number;
  attempts_max?: number;
  inbox_email?: string | null;
}

const isLinkedIn = (channel: string) => channel.startsWith("linkedin") || channel === "reply_linkedin";

/** One step's delivery status in a sentence, with times on the rep's own clock (spec 40.2). Never a raw code. */
export function deliveryLine({ state, channel, reason, at, next_attempt_at: next, attempt = 0, attempts_max: most = 3, inbox_email: inbox }: Line, now: Date = new Date()): string {
  const after = reason ? ` ${reason}` : "";
  switch (state) {
    case "needs_you":
      return reason ?? "It can't go without you.";
    case "retrying":
      return `Didn't go: ${reason ?? "it'll be tried again."}${next ? ` Trying again at ${clockTime(next, now)} (attempt ${Math.min(attempt + 1, most)} of ${most}).` : ""}`;
    case "queued":
      if (isLinkedIn(channel)) return reason ?? "Send it on LinkedIn yourself, then press Mark sent. Watchtower checks that it went.";
      return at ? `${goesOut(at, now)}.${after}` : (reason ?? "Finding it a slot.");
    case "sending":
      return isLinkedIn(channel) ? "Sending from your LinkedIn now" : "Sending now";
    case "sent":
      return `Sent ${at ? clockTime(at, now) : ""}${isLinkedIn(channel) ? " on LinkedIn" : inbox ? ` from ${inbox}` : ""}.${after}`;
    case "done_by_hand":
      return `Done by hand ${at ? clockTime(at, now) : ""}`.trim();
    case "bounced":
      return reason ?? "Bounced. Correct the address, or ask an admin to validate it, before trying again.";
    case "skipped":
      return reason ?? "Skipped";
    default:
      return reason ?? "";
  }
}
