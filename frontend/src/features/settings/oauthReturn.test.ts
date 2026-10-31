import { describe, expect, it } from "vitest";

import { oauthReturn } from "./oauthReturn";

const read = (query: string) => oauthReturn(new URLSearchParams(query));

describe("oauthReturn", () => {
  it("opens your email settings after connecting your Gmail", () => {
    expect(read("gmail_connected=1&email=sam%40beacon.li")).toMatchObject({ section: "email", ok: true, message: expect.stringContaining("sam@beacon.li") });
  });

  it("opens integrations for the report sender and Zippy's calendar", () => {
    expect(read("report_sender=connected&email=reports%40beacon.li")).toMatchObject({ section: "integrations", ok: true, message: expect.stringContaining("reports@beacon.li") });
    expect(read("zippy_calendar=error")).toMatchObject({ section: "integrations", ok: false });
  });

  it("sends a failed Gmail connection to your own email settings", () => {
    expect(read("gmail=error")).toMatchObject({ section: "email", ok: false });
  });

  it("opens outreach inboxes, and says why one didn't connect", () => {
    expect(read("outreach_inbox=connected&email=ada%40trybeacon.co")).toMatchObject({ section: "inboxes", ok: true, message: expect.stringContaining("ada@trybeacon.co") });
    expect(read("outreach_inbox=domain")).toMatchObject({ section: "inboxes", ok: false, message: expect.stringContaining("outreach domains") });
    expect(read("outreach_inbox=whatever")).toMatchObject({ section: "inboxes", ok: false });
  });

  it("ignores everything else", () => {
    expect(read("field=deal.source")).toBeNull();
  });
});
