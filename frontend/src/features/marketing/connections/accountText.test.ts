import { describe, expect, it } from "vitest";

import { accountText } from "./connections";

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
});
