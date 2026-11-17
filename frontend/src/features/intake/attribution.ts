import type { InboundLead } from "@/shared/api/generated/model";
import { ATTRIBUTION_FIELDS, type AttributionKey } from "./mapping";

/** Where a lead came from, as the API carries it (every key optional). */
export type Attribution = Partial<Record<AttributionKey, string | null>>;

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
