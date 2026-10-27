import { describe, expect, it } from "vitest";

import { oauthReturn } from "./oauthReturn";

const read = (query: string, isAdmin = false) => oauthReturn(new URLSearchParams(query), isAdmin);

describe("oauthReturn", () => {
  it("opens your email settings after connecting your Gmail", () => {
    expect(read("gmail_connected=1&email=sam%40beacon.li")).toMatchObject({ section: "email", ok: true, message: expect.stringContaining("sam@beacon.li") });
  });

  it("opens integrations for the workspace mailboxes and calendar", () => {
    expect(read("gmail=connected")).toMatchObject({ section: "integrations", ok: true });
    expect(read("report_sender=connected&email=reports%40beacon.li")).toMatchObject({ section: "integrations", ok: true, message: expect.stringContaining("reports@beacon.li") });
    expect(read("zippy_calendar=error")).toMatchObject({ section: "integrations", ok: false });
  });

  it("sends a failed Gmail connection to the section the person most likely came from", () => {
    expect(read("gmail=error", true)?.section).toBe("integrations");
    expect(read("gmail=error", false)?.section).toBe("email");
  });

  it("ignores everything else", () => {
    expect(read("field=deal.source")).toBeNull();
  });
});
