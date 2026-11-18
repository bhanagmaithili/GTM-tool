import { describe, expect, it } from "vitest";

import { checkCtaLinks } from "./ctaLinks";

describe("checkCtaLinks (Link for CTA button names)", () => {
  it("accepts empty and the entry for the contact page", () => {
    expect(checkCtaLinks("")).toBeNull();
    expect(checkCtaLinks("  ")).toBeNull();
    expect(checkCtaLinks('{"demo_request": "https://www.beacon.li/contact-us"}')).toBeNull();
  });

  it("says in plain words what is wrong: not JSON, not an object, http, a path, javascript:", () => {
    expect(checkCtaLinks("demo_request=https://x.io")).toMatch(/not valid JSON/);
    expect(checkCtaLinks('["x"]')).toMatch(/JSON object/);
    for (const bad of ["http://www.beacon.li/contact-us", "/contact-us", "javascript:alert(1)", "www.beacon.li", ""]) {
      expect(checkCtaLinks(JSON.stringify({ demo_request: bad }))).toMatch(/"demo_request" must be a full https:\/\/ address/);
    }
    expect(checkCtaLinks('{"demo_request": 5}')).toMatch(/full https:\/\//);
  });
});
