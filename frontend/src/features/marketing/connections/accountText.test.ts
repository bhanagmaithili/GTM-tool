import { describe, expect, it } from "vitest";

import { accountShown, accountText } from "./connections";

describe("accountText", () => {
  it("says what a bare id is", () => {
    expect(accountText({ key: "linkedin_ads", account: "515605957" })).toBe("Ad account 515605957");
    expect(accountText({ key: "ga4", account: "485816560" })).toBe("GA4 property 485816560");
    expect(accountText({ key: "youtube", account: "UC-abc_123" })).toBe("Channel UC-abc_123");
  });
  it("leaves a site or a URL as it is, and shows a dash when there is none", () => {
    expect(accountText({ key: "search_console", account: "sc-domain:beacon.li" })).toBe("sc-domain:beacon.li");
    expect(accountText({ key: "framer", account: "https://framer.com/projects/x" })).toBe("https://framer.com/projects/x");
    expect(accountText({ key: "g2", account: null })).toBe("—");
  });

  it("shows the name first and the id small: a host for a URL, 'Name not stored' for a bare id, long ids shortened", () => {
    expect(accountShown({ key: "beacontrack", account: "https://abcd.supabase.co" })).toMatchObject({ name: "abcd.supabase.co", missing: false, id: null, full: "https://abcd.supabase.co" });
    expect(accountShown({ key: "linkedin_ads", account: "515605957" })).toMatchObject({ name: "Name not stored", missing: true, id: "Ad account 515605957" });
    const g2 = accountShown({ key: "g2", account: "fff55f7a-ae91-479c-8abc-123456789012" });
    expect(g2.id).toBe("Product fff55f7a…");
    expect(g2.full).toBe("Product fff55f7a-ae91-479c-8abc-123456789012");
    expect(accountShown({ key: "search_console", account: "sc-domain:beacon.li" })).toMatchObject({ name: "sc-domain:beacon.li", missing: false, id: null });
    expect(accountShown({ key: "g2", account: null }).name).toBe("—");
  });
});
