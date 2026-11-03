import { parseChannel } from "@/shared/lib/channels";

interface Origin {
  events: string[];
  lead_origin: string | null;
  marketing_channel: string | null;
  account: { lead_origin?: string | null; marketing_channel?: string | null; events?: string[] } | null;
}

/**
 * Where someone came from, for the small tag on their row and page: "Event: Technavik 2.0", or "Marketing: Google Ads".
 * Someone unmarked at a marketing-only account came from wherever the account did. Nothing for anyone else.
 */
export function originTag(person: Origin, channelName: (value: string | null | undefined) => string): string | null {
  const fromAccount = person.account?.lead_origin === "marketing";
  const own = person.lead_origin === "marketing";
  if (!own && !fromAccount && !person.events.length) return null;
  const events = person.events.length ? person.events : fromAccount ? (person.account?.events ?? []) : [];
  const channel = (own ? person.marketing_channel : null) ?? person.account?.marketing_channel ?? null;
  const event = events[0] ?? (parseChannel(channel).base.toLowerCase() === "events" ? parseChannel(channel).detail.trim() : "");
  if (event) return `Event: ${event}${events.length > 1 ? ` +${events.length - 1}` : ""}`;
  const name = channelName(channel);
  return name ? `Marketing: ${name}` : "Marketing";
}
