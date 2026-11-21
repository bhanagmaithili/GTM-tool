import type { ConnectionRow } from "@/shared/api/generated/model";

export const KINDS = [
  { value: "source", label: "Research sources" },
  { value: "destination", label: "Destinations" },
  { value: "ads", label: "Ad platforms" },
] as const;

export const STATUSES = [
  { value: "connected", label: "Connected", tone: "success" },
  { value: "needs_sign_in", label: "Needs sign-in", tone: "warning" },
  { value: "not_connected", label: "Not connected", tone: "neutral" },
] as const;

export const statusOf = (value: string) => STATUSES.find((s) => s.value === value) ?? { value, label: value, tone: "neutral" as const };

/** Rows of one kind (or every kind), optionally of one status, in the order the server sent them. */
export function visible(rows: ConnectionRow[], kind: string, status: string): ConnectionRow[] {
  return rows.filter((r) => (kind === "all" || r.kind === kind) && (status === "all" || r.status === status));
}

export type AccountShown = {
  /** The readable part: a site, a host, or what the id is ("Ad account"). */
  name: string;
  /** The small secondary part: the id, shortened when long, shown on one line. Null when the name is the whole value. */
  id: string | null;
  /** The full value, for a tooltip. */
  full: string | null;
};

/** What the saved id is, as a friendly label for the row. */
const LABEL: Record<string, string> = {
  ga4: "Google Analytics property",
  linkedin_page: "LinkedIn page",
  linkedin_ads: "LinkedIn ad account",
  linkedin_leads: "LinkedIn ad account",
  reddit_ads: "Reddit ad account",
  google_ads: "Google Ads customer",
  youtube: "YouTube channel",
  zoom: "Zoom account",
  g2: "G2 product",
};

/** A tool saved as a URL: say what it is, with the host small. */
const URL_LABEL: Record<string, string> = { beacontrack: "BeaconTrack project", framer: "Framer project" };

const SHORT_ID = 12;

/** Label first, id second. No third-party lookups: the records hold only ids and URLs, so a URL shows its host and a bare id shows what it is ("Ad account") with the id small beside it. */
export function accountShown(row: Pick<ConnectionRow, "key" | "account">): AccountShown {
  const value = row.account;
  if (!value) return { name: "—", id: null, full: null };
  if (/^https?:\/\//i.test(value)) {
    const label = URL_LABEL[row.key];
    try {
      const host = new URL(value).host;
      return label ? { name: label, id: host, full: value } : { name: host, id: null, full: value };
    } catch {
      return { name: value, id: null, full: value };
    }
  }
  const label = LABEL[row.key];
  if (label && /^[\w-]+$/.test(value)) return { name: label, id: value.length > SHORT_ID ? `${value.slice(0, 8)}…` : value, full: `${label} ${value}` };
  return { name: value, id: null, full: value };
}
