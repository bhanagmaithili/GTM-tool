import { describe, expect, it } from "vitest";

import type { HealthReport, Misattached } from "@/shared/api/legacyAccounts";
import { splitMisattached, withoutRows } from "./review";

const row = (contact: string, account: string, domain: string, cause: Misattached["likely_cause"]): Misattached => ({
  contact_id: contact,
  contact_name: contact,
  contact_email: `${contact}@${domain}`,
  contact_domain: domain,
  current_company_id: account,
  current_company_name: account.toUpperCase(),
  current_company_domain: `${account}.com`,
  suggested_company_id: null,
  suggested_company_name: null,
  domain_owner_id: cause === "misattached" ? "owner" : null,
  domain_owner_name: cause === "misattached" ? "Owner Co" : null,
  likely_cause: cause,
  evidence: "",
});

describe("needs review", () => {
  it("groups alias gaps by account and domain, biggest first, and keeps real misattachments apart", () => {
    const rows = [row("a", "acme", "acme-labs.com", "alias_gap"), row("b", "acme", "acme-labs.com", "alias_gap"), row("c", "beta", "b2.io", "alias_gap"), row("d", "acme", "other.com", "misattached")];
    const { gaps, misattached } = splitMisattached(rows);
    expect(gaps.map((gap) => [gap.accountId, gap.domain, gap.prospects.length])).toEqual([
      ["acme", "acme-labs.com", 2],
      ["beta", "b2.io", 1],
    ]);
    expect(misattached.map((item) => item.contact_id)).toEqual(["d"]);
  });

  it("drops fixed rows and lowers each section's totals", () => {
    const report: HealthReport = {
      generated_at: "2026-10-27T10:00:00Z",
      sdr_conflicts: { total: 5, rows: [{ company_id: "x", company_name: "X", company_sdr_id: "s1", company_sdr_name: "S1", contact_sdr_id: "s2", contact_sdr_name: "S2", prospect_count: 3 }] },
      misattached: { total: 9, alias_gap_total: 6, misattached_total: 3, rows: [row("a", "acme", "acme-labs.com", "alias_gap"), row("d", "acme", "other.com", "misattached")] },
      domain_corrections: { total: 2, rows: [{ company_id: "acme", company_name: "Acme", current_domain: "acme.co", suggested_domain: "acme.com", evidence_count: 4, suggested_domain_taken: false }] },
    };
    const next = withoutRows(report, { sdr: (key) => key === "x:s2", prospects: ["a"], domains: ["acme"] });
    expect(next.sdr_conflicts).toEqual({ total: 4, rows: [] });
    expect([next.misattached.total, next.misattached.alias_gap_total, next.misattached.misattached_total]).toEqual([8, 5, 3]);
    expect(next.domain_corrections.total).toBe(1);
  });
});
