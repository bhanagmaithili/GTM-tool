import type { InboundLead } from "@/shared/api/generated/model";
import { ATTRIBUTION_FIELDS, type AttributionKey } from "./mapping";

/** The ad platforms' click IDs a website form carries in hidden fields; read-only here, shown with the rest of where a lead came from. */
export const CLICK_ID_LABELS = {
  gclid: "Google click ID",
  gbraid: "Google click ID (app to web)",
  wbraid: "Google click ID (web to app)",
  li_fat_id: "LinkedIn click ID",
  rdt_cid: "Reddit click ID",
  fbclid: "Meta click ID",
  fbc: "Meta click cookie",
} as const;
export type ClickIdKey = keyof typeof CLICK_ID_LABELS;
export const CLICK_ID_FIELDS = Object.keys(CLICK_ID_LABELS) as ClickIdKey[];

/** The CRM's own placement of a touch (set by the CRM from the click ID, UTMs and referrer, never typed), and the site that sent the visit. */
export type TouchKey = "touch_channel" | "touch_group" | "referrer_url";

/** Where a lead came from, as the API carries it (every key optional). */
export type Attribution = Partial<Record<AttributionKey | ClickIdKey | TouchKey, string | null>>;

/** "Google Ads · Paid", "Direct": the channel the CRM placed a lead in, or null when it didn't. */
export function channelOf(attribution: Attribution | null | undefined): string | null {
  const channel = attribution?.touch_channel?.trim();
  if (!channel) return null;
  const group = attribution?.touch_group?.trim();
  return group && group !== channel ? `${channel} · ${group}` : channel;
}

export const ATTRIBUTION_LABELS: Record<AttributionKey, string> = {
  campaign: "Campaign",
  asset: "Asset",
  utm_source: "UTM source",
  utm_medium: "UTM medium",
  utm_campaign: "UTM campaign",
  utm_content: "UTM content",
  utm_term: "UTM term",
  landing_page_url: "Landing page URL",
};

/** The attribution on a lead; read through a local type until the generated client has the field. */
export const attributionOf = (lead: InboundLead): Attribution | null => (lead as InboundLead & { attribution?: Attribution | null }).attribution ?? null;

/** Only the filled values, trimmed; null when none. */
export function filledAttribution(values: Attribution): Attribution | null {
  const entries = ATTRIBUTION_FIELDS.map((key) => [key, (values[key] ?? "").trim()] as const).filter(([, value]) => value);
  return entries.length ? Object.fromEntries(entries) : null;
}

/** source · medium · campaign, whichever are there (campaign falls back to the UTM campaign). */
export function attributionChips(attribution: Attribution | null): string[] {
  if (!attribution) return [];
  return [attribution.utm_source, attribution.utm_medium, attribution.campaign || attribution.utm_campaign].filter((part): part is string => Boolean(part));
}

/** The page a lead landed on, without its query string or fragment (host and path); null when none was recorded. */
export function pageCameFrom(attribution: Attribution | null): string | null {
  const raw = (attribution?.landing_page_url ?? "").trim();
  if (!raw) return null;
  try {
    const url = new URL(raw);
    return `${url.host}${url.pathname.replace(/\/$/, "") || "/"}`;
  } catch {
    return raw.split(/[?#]/)[0] || null;
  }
}
