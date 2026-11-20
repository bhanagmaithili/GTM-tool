import { describe, expect, it } from "vitest";

import { postLinkFor } from "./postLinks";

describe("postLinkFor: one link per kind of piece, from a constant map", () => {
  it.each([
    ["newsletter", null, /brevo/i],
    ["post", "LinkedIn company page", /linkedin\.com/],
    ["founder_post", null, /linkedin\.com/],
    ["listing", "G2", /g2\.com/],
    ["listing", "Capterra reviews", /capterra\.com/],
    ["article", null, /framer\.com/],
    ["comparison_page", null, /framer\.com/],
  ])("%s %s", (kind, channel, url) => {
    expect(postLinkFor({ kind, channel })?.url).toMatch(url);
  });
  it("says when the address is the tool's general site, and has none for a kind with no known place", () => {
    expect(postLinkFor({ kind: "listing", channel: "G2" })?.generic).toBe(true);
    expect(postLinkFor({ kind: "post" })?.generic).toBe(false);
    expect(postLinkFor({ kind: "pitch" })).toBeNull();
  });
});
