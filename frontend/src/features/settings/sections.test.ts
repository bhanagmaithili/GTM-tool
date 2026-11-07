import { describe, expect, it } from "vitest";

import { SECTIONS } from "./sections";

describe("the FAQs entry in the Settings sidebar", () => {
  it("sits under AI & knowledge next to Sales Library and Beacon facts, and is for admins and whoever may review sourcing", () => {
    const keys = SECTIONS.filter((section) => section.group === "AI & knowledge").map((section) => section.key);
    expect(keys.indexOf("faqs")).toBe(keys.indexOf("beacon-facts") + 1);
    expect(SECTIONS.find((section) => section.key === "faqs")).toMatchObject({ label: "FAQs", access: "admin", capability: "review_sales_sourcing" });
  });
});
