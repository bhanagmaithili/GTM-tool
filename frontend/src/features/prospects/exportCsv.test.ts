import { describe, expect, it } from "vitest";

import type { ProspectListItem, ProspectOptions } from "@/shared/api/generated/model";
import { prospectsCsv } from "./exportCsv";

const OPTIONS: ProspectOptions = {
  statuses: [{ value: "meeting_booked", label: "Meeting Booked" }],
  personas: [{ value: "champion", label: "Champion" }],
  sequence_statuses: [],
  call_outcomes: [],
  linkedin_statuses: [],
  account_statuses: [],
  events: [],
};

const row = (overrides: Partial<ProspectListItem>): ProspectListItem => ({
  id: "1",
  name: "Ana Diaz",
  title: "VP Implementation",
  email: "ana@acme.example",
  email_verified: true,
  phone: null,
  linkedin_url: null,
  persona: "champion",
  seniority: "vp",
  timezone: null,
  status: "meeting_booked",
  sequence_status: null,
  call_disposition: null,
  linkedin_status: null,
  account: { id: "a", name: "Acme", domain: "acme.example", status: null },
  owner: null,
  sdr: { id: "u", name: "Sam Sdr" },
  calls: 2,
  email_opens: 0,
  events: ["SaaStr", "HR Tech"],
  lead_origin: null,
  marketing_channel: null,
  domain_mismatch: false,
  last_touch_at: null,
  next_followup_at: null,
  created_at: "2026-10-01T10:00:00Z",
  ...overrides,
});

describe("prospects CSV", () => {
  it("writes labels, not codes", () => {
    const [, line] = prospectsCsv([row({})], OPTIONS).split("\r\n");
    expect(line).toContain("Meeting Booked");
    expect(line).toContain("Champion");
    expect(line).toContain("SaaStr; HR Tech");
    expect(line).toContain("Sam Sdr");
  });

  it("keeps formulas from running in spreadsheets", () => {
    const [, line] = prospectsCsv([row({ title: "=HYPERLINK(\"x\")" })], OPTIONS).split("\r\n");
    expect(line).toContain(`"'=HYPERLINK(""x"")"`);
  });
});
