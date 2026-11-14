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
  buying_role: "champion",
  prospect_status: "ready",
  email_grade: null,
  email_status: "unknown",
  email_sendable: true,
  do_not_contact: false,
  phone_type: null,
  phone_status: "unknown",
  cooldown_until: null,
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

  it("says what a campaign would do with the email", () => {
    const [header, open, held] = prospectsCsv([row({}), row({ email_grade: "C", email_sendable: false })], OPTIONS).split("\r\n");
    expect(header).toContain("Email grade,Campaigns can email,Do not contact");
    expect(open).toContain("Grade B,Yes");
    expect(held).toContain("Grade C,No");
  });

  it("keeps formulas from running in spreadsheets", () => {
    const [, line] = prospectsCsv([row({ title: "=HYPERLINK(\"x\")" })], OPTIONS).split("\r\n");
    expect(line).toContain(`"'=HYPERLINK(""x"")"`);
  });
});

describe("prospectsCsv tags", () => {
  it("adds a Tags column with the names given, and leaves it empty for a person with none", () => {
    const csv = prospectsCsv([row({ id: "1" }), row({ id: "2", name: "Bo" })], OPTIONS, new Map([["1", "Hot; Q4"]]));
    const [header, first, second] = csv.trim().split(/\r?\n/);
    expect(header.endsWith('Added,Tags')).toBe(true);
    expect(first.endsWith(',Hot; Q4')).toBe(true);
    expect(second.endsWith(",")).toBe(true);
  });
});
