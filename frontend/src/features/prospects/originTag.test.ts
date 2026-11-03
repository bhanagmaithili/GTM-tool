import { describe, expect, it } from "vitest";

import { originTag } from "./originTag";

const name = (value: string | null | undefined) => (value === "linkedin_ads" ? "LinkedIn Ads" : (value ?? ""));
const person = (fields: Partial<Parameters<typeof originTag>[0]> = {}) => ({ events: [], lead_origin: null, marketing_channel: null, account: null, ...fields });

describe("the tag saying where someone came from", () => {
  it("names the event first", () => {
    expect(originTag(person({ lead_origin: "marketing", events: ["Technavik 2.0"], marketing_channel: "events:Technavik 2.0" }), name)).toBe("Event: Technavik 2.0");
    expect(originTag(person({ lead_origin: "marketing", events: ["Technavik 2.0", "CS Summit"] }), name)).toBe("Event: Technavik 2.0 +1");
  });

  it("reads the event from the channel when that's all there is", () => {
    expect(originTag(person({ lead_origin: "marketing", marketing_channel: "events:CCO Summit, San Francisco" }), name)).toBe("Event: CCO Summit, San Francisco");
  });

  it("names the channel otherwise, and just says Marketing with neither", () => {
    expect(originTag(person({ lead_origin: "marketing", marketing_channel: "linkedin_ads" }), name)).toBe("Marketing: LinkedIn Ads");
    expect(originTag(person({ lead_origin: "marketing" }), name)).toBe("Marketing");
  });

  it("uses the account's for someone unmarked at a marketing-only account", () => {
    expect(originTag(person({ account: { lead_origin: "marketing", events: ["CS Summit"], marketing_channel: "Events" } }), name)).toBe("Event: CS Summit");
    expect(originTag(person({ account: { lead_origin: "marketing", events: [], marketing_channel: "linkedin_ads" } }), name)).toBe("Marketing: LinkedIn Ads");
  });

  it("says nothing for someone sales found", () => {
    expect(originTag(person(), name)).toBeNull();
    expect(originTag(person({ account: { lead_origin: null, events: ["CS Summit"], marketing_channel: "events:CS Summit" } }), name)).toBeNull();
  });
});
