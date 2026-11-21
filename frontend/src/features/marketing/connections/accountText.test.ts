import { describe, expect, it } from "vitest";

import { accountShown } from "./connections";

describe("accountShown", () => {
  it("shows a friendly label first and the id small: a host for a URL, the label for a bare id, long ids shortened, never 'Name not stored'", () => {
    expect(accountShown({ key: "beacontrack", account: "https://abcd.supabase.co" })).toMatchObject({ name: "BeaconTrack project", id: "abcd.supabase.co", full: "https://abcd.supabase.co" });
    expect(accountShown({ key: "linkedin_ads", account: "515605957" })).toMatchObject({ name: "LinkedIn ad account", id: "515605957" });
    expect(accountShown({ key: "ga4", account: "485816560" })).toMatchObject({ name: "Google Analytics property", id: "485816560" });
    expect(accountShown({ key: "youtube", account: "UCJ0jPKDujGWEn00IoR2RG5g" })).toMatchObject({ name: "YouTube channel", id: "UCJ0jPKD…" });
    const g2 = accountShown({ key: "g2", account: "fff55f7a-ae91-479c-8abc-123456789012" });
    expect(g2).toMatchObject({ name: "G2 product", id: "fff55f7a…", full: "G2 product fff55f7a-ae91-479c-8abc-123456789012" });
    expect(JSON.stringify(g2)).not.toContain("Name not stored");
    expect(accountShown({ key: "search_console", account: "sc-domain:beacon.li" })).toMatchObject({ name: "sc-domain:beacon.li", id: null });
    expect(accountShown({ key: "g2", account: null }).name).toBe("—");
  });

  it("puts a typed name first with the id small, for an id, a URL and a plain site", () => {
    expect(accountShown({ key: "youtube", account: "UCJ0jPKDujGWEn00IoR2RG5g", account_name: "Beacon on YouTube" })).toMatchObject({ name: "Beacon on YouTube", id: "YouTube channel UCJ0jPKD…" });
    expect(accountShown({ key: "beacontrack", account: "https://abcd.supabase.co", account_name: "Beacon AI answers" })).toMatchObject({ name: "Beacon AI answers", id: "abcd.supabase.co" });
    expect(accountShown({ key: "search_console", account: "sc-domain:beacon.li", account_name: "Beacon site" })).toMatchObject({ name: "Beacon site", id: "sc-domain:beacon.li" });
    expect(accountShown({ key: "g2", account: "42", account_name: "  " })).toMatchObject({ name: "G2 product", id: "42" }); // a blank name is no name
  });
});
