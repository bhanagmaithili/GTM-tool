import type { HealthReport, Misattached } from "@/shared/api/legacyAccounts";

/** Every prospect on one account whose email domain the account doesn't claim yet: one alias fixes them all. */
export interface AliasGap {
  key: string;
  domain: string;
  accountId: string;
  accountName: string;
  accountDomain: string | null;
  prospects: Misattached[];
}

/**
 * The misattached report covers two opposite problems. Most rows are alias
 * gaps (the prospect is filed right, on an acquisition or brand of its
 * account, and only the account is missing the domain); moving those would
 * scatter an account that was consolidated on purpose. Only rows whose domain
 * another live account owns are real misattachments.
 */
export function splitMisattached(rows: Misattached[]): { gaps: AliasGap[]; misattached: Misattached[] } {
  const groups = new Map<string, AliasGap>();
  for (const row of rows) {
    if (row.likely_cause !== "alias_gap" || !row.contact_domain) continue;
    const key = `${row.current_company_id}:${row.contact_domain}`;
    const group = groups.get(key);
    if (group) group.prospects.push(row);
    else
      groups.set(key, {
        key,
        domain: row.contact_domain,
        accountId: row.current_company_id,
        accountName: row.current_company_name || "Unnamed account",
        accountDomain: row.current_company_domain,
        prospects: [row],
      });
  }
  return {
    gaps: [...groups.values()].sort((a, b) => b.prospects.length - a.prospects.length || a.accountName.localeCompare(b.accountName)),
    misattached: rows.filter((row) => row.likely_cause === "misattached"),
  };
}

/** The report with the rows a fix resolved taken out, and its totals lowered to match. */
export function withoutRows(report: HealthReport, resolved: { sdr?: (key: string) => boolean; prospects?: string[]; domains?: string[] }): HealthReport {
  const sdrRows = report.sdr_conflicts.rows.filter((row) => !resolved.sdr?.(`${row.company_id}:${row.contact_sdr_id}`));
  const gone = new Set(resolved.prospects ?? []);
  const kept = report.misattached.rows.filter((row) => !gone.has(row.contact_id));
  const dropped = report.misattached.rows.filter((row) => gone.has(row.contact_id));
  const gapsDropped = dropped.filter((row) => row.likely_cause === "alias_gap").length;
  const fixedDomains = new Set(resolved.domains ?? []);
  const domainRows = report.domain_corrections.rows.filter((row) => !fixedDomains.has(row.company_id));
  return {
    ...report,
    sdr_conflicts: { total: Math.max(0, report.sdr_conflicts.total - (report.sdr_conflicts.rows.length - sdrRows.length)), rows: sdrRows },
    misattached: {
      total: Math.max(0, report.misattached.total - dropped.length),
      alias_gap_total: Math.max(0, report.misattached.alias_gap_total - gapsDropped),
      misattached_total: Math.max(0, report.misattached.misattached_total - (dropped.length - gapsDropped)),
      rows: kept,
    },
    domain_corrections: { total: Math.max(0, report.domain_corrections.total - (report.domain_corrections.rows.length - domainRows.length)), rows: domainRows },
  };
}
