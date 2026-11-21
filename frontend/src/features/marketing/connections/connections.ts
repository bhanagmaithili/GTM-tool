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

/** What the saved account value is, so a bare id reads as a thing ("Ad account 515605957"), not a number on its own. A site or a URL is already readable and stays as it is. */
const ACCOUNT_WORD: Record<string, string> = {
  ga4: "GA4 property",
  linkedin_page: "Page",
  linkedin_ads: "Ad account",
  linkedin_leads: "Ad account",
  reddit_ads: "Ad account",
  google_ads: "Customer",
  youtube: "Channel",
  zoom: "Account",
  g2: "Product",
};

export function accountText(row: Pick<ConnectionRow, "key" | "account">): string {
  if (!row.account) return "—";
  const word = ACCOUNT_WORD[row.key];
  return word && /^[\w-]+$/.test(row.account) ? `${word} ${row.account}` : row.account;
}
