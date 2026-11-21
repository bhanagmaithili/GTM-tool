import type { ConnectionRow } from "@/shared/api/generated/model";

/** Which connection (Workflows > Connections) each research source or destination needs. A source with no entry (SEO ideas job, call themes, FAQ suggestions, competitor claims, approved facts) is read from inside the CRM and needs none. */
const SOURCE_NEEDS: Record<string, string> = { "Search Console queries": "search_console", "GA4 pages": "ga4", "AI-answers data": "beacontrack", "G2 reviews": "g2" };
const DESTINATION_NEEDS: Record<string, string> = { Framer: "framer", Brevo: "brevo", "LinkedIn profile": "linkedin_page", "LinkedIn company page": "linkedin_page", YouTube: "youtube", Reddit: "reddit_api" };

/** Plain warnings (never a block) for what a channel chose that is not connected yet: "G2 reviews is not connected yet...". Empty while the connections are unknown. */
export function connectionWarnings(section: string, values: Record<string, unknown>, rows: ConnectionRow[] | undefined): string[] {
  if (!rows) return [];
  const status = new Map(rows.map((r) => [r.key, r.status]));
  const chosen = (key: string): string[] => { const v = values[key]; return Array.isArray(v) ? v.map(String) : v ? [String(v)] : []; };
  const picks = section === "Research inputs" ? chosen("sources").map((s) => [s, SOURCE_NEEDS[s]]) : section === "Destination and publishing" ? chosen("destination").map((s) => [s, DESTINATION_NEEDS[s]]) : [];
  return picks.filter(([, key]) => key && status.has(key) && status.get(key) !== "connected").map(([name]) => `${name} is not connected yet (see Workflows > Connections). Until it is, it gives no data here.`);
}
