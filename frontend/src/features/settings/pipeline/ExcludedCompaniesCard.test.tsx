import { describe, expect, it } from "vitest";

import { domainsOf } from "./excludedApi";

describe("domainsOf", () => {
  it("splits a pasted list by lines, commas and spaces, and drops repeats", () => {
    expect(
      domainsOf("rocketlane.com\nsalesforce.com, rocketlane.com  ;x.io"),
    ).toEqual(["rocketlane.com", "salesforce.com", "x.io"]);
  });
  it("is empty for blank text", () => {
    expect(domainsOf("  \n ")).toEqual([]);
  });
});
