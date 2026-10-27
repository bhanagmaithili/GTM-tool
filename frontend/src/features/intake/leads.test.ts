import { describe, expect, it } from "vitest";

import type { InboundLead } from "@/shared/api/generated/model";
import { acceptPath, leadName, leadOrigin } from "./leads";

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
});
