import { describe, expect, it } from "vitest";

import type { InboundLead } from "@/shared/api/generated/model";
import { acceptPath, leadName, leadOrigin, setsAccountOwner } from "./leads";

const lead = (fields: Partial<InboundLead>) =>
  ({
    id: "l1",
    received_at: "2026-10-27T09:00:00Z",
    source: "api",
    status: "pending",
    channel: "other:Website",
    channel_label: "Other · Website",
    form: "Demo request",
    sender: "Website forms",
    first_name: "Ada",
    last_name: "Lovelace",
    email: "ada@acme.example",
    account: null,
    prospect: null,
    ...fields,
  }) as InboundLead;

describe("leads", () => {
  it("names a lead by person, then email", () => {
    expect(leadName(lead({}))).toBe("Ada Lovelace");
    expect(leadName(lead({ first_name: null, last_name: null }))).toBe("ada@acme.example");
  });

  it("picks the accept path from what the lead matches", () => {
    expect(acceptPath(lead({ prospect: { id: "p1", name: "Ada Lovelace", owner: null, marketing: false } }))).toBe("existing");
    expect(acceptPath(lead({ account: { id: "a1", name: "Acme", owner: null, marketing: true } }))).toBe("marketing_account");
    expect(acceptPath(lead({ account: { id: "a1", name: "Acme", owner: null, marketing: false } }))).toBe("sales_account");
    expect(acceptPath(lead({}))).toBe("new");
  });

  it("sets a sales (maybe shared) account's own owner only for admins; Marketing Inbound's accounts for marketing too", () => {
    expect(setsAccountOwner("marketing_account", false)).toBe(true);
    expect(setsAccountOwner("new", false)).toBe(true);
    // The marketing role accepting onto an unowned sales or shared account leaves its sourcing pair alone.
    expect(setsAccountOwner("sales_account", false)).toBe(false);
    expect(setsAccountOwner("sales_account", true)).toBe(true);
  });

  it("says where a lead came from without naming an imported event twice", () => {
    expect(leadOrigin(lead({}))).toEqual(["Other · Website", "Demo request", "Website forms"]);
    expect(leadOrigin(lead({ source: "import", channel_label: "Events · HR Tech Summit", form: "HR Tech Summit", sender: "Morgan Ellis" }))).toEqual([
      "Events · HR Tech Summit",
      "Imported by Morgan Ellis",
    ]);
    expect(leadOrigin(lead({ source: "import", channel_label: "Paid · LinkedIn", form: "Webinar list", sender: null }))).toEqual([
      "Paid · LinkedIn",
      "Webinar list",
      "Imported list",
    ]);
  });

  it("says Website form, with the form name kept, for a website delivery", () => {
    expect(leadOrigin(lead({ source: "website", channel_label: "ROI calculator", form: "Calculator form", sender: null }))).toEqual(["ROI calculator", "Calculator form", "Website form"]);
    expect(leadOrigin(lead({ source: "website", channel_label: "ROI calculator", form: "ROI calculator", sender: null }))).toEqual(["ROI calculator", "Website form"]);
  });
});
