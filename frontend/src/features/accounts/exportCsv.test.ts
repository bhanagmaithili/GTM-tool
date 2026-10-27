import { describe, expect, it } from "vitest";

import type { AccountListItem } from "@/shared/api/generated/model";
import { accountsCsv } from "./exportCsv";

const row = (overrides: Partial<AccountListItem>): AccountListItem => ({
  id: "1",
  name: "Acme",
  domain: "acme.example",
  domain_unresolved: false,
  account_status: null,
  disposition: null,
  employee_count: null,
  enriched_at: null,
  events: [],
  headquarters: null,
  icp_score: 80,
  icp_tier: "hot",
  industry: null,
  lead_origin: null,
  owner: { id: "u1", name: "Riley Chen" },
  priority_tag: null,
  prospect_count: 3,
  recommended_outreach_lane: null,
  sdr: null,
  created_at: "2026-10-26T10:00:00Z",
  updated_at: "2026-10-26T10:00:00Z",
  intent_score: null,
  intent: null,
  journey_stage: null,
  last_touch_at: null,
  ...overrides,
});

describe("accountsCsv", () => {
  it("writes a header and one line per account, with labels", () => {
    const options = { tiers: [{ value: "hot", label: "Hot" }], statuses: [], dispositions: [], lanes: [], events: [], journey_stages: [], quiet_after_days: 14 };
    const [header, line] = accountsCsv([row({})], options).split("\r\n");

    expect(header.startsWith("Account,Domain,ICP tier,ICP score")).toBe(true);
    expect(line).toBe("Acme,acme.example,Hot,80,,,Riley Chen,,3,,,,Sales,2026-10-26");
  });

  it("quotes commas and quotes, and keeps formulas from running in spreadsheets", () => {
    const [, line] = accountsCsv([row({ name: '=HYPERLINK("x")', industry: "HR, payroll" })], undefined).split("\r\n");

    expect(line.startsWith(`"'=HYPERLINK(""x"")"`)).toBe(true);
    expect(line).toContain('"HR, payroll"');
  });
});
