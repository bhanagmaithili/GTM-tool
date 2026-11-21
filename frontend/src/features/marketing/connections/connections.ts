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

/** The typed name first (when one was typed on the Settings card), else a friendly label; the id small beside it. No lookup is made: the records hold ids and URLs, and a name only when someone typed one. */
export function accountShown(row: Pick<ConnectionRow, "key" | "account"> & { account_name?: string | null }): AccountShown {
  const value = row.account;
  const typed = row.account_name?.trim() || null;
  if (!value) return { name: typed ?? "—", id: null, full: typed };
  if (/^https?:\/\//i.test(value)) {
    const label = typed ?? URL_LABEL[row.key];
    try {
      const host = new URL(value).host;
      return label ? { name: label, id: host, full: value } : { name: host, id: null, full: value };
    } catch {
      return { name: typed ?? value, id: null, full: value };
    }
  }
  const word = LABEL[row.key];
  if (word && /^[\w-]+$/.test(value)) {
    const short = value.length > SHORT_ID ? `${value.slice(0, 8)}…` : value;
    return typed ? { name: typed, id: `${word} ${short}`, full: `${typed}: ${word} ${value}` } : { name: word, id: short, full: `${word} ${value}` };
  }
  return { name: typed ?? value, id: typed ? value : null, full: value };
}
