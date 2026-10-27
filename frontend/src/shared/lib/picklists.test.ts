import { describe, expect, it } from "vitest";

import type { PicklistOption } from "@/shared/api/generated/model";
import { colorOf, filterOptions, hasFlag, labelOf } from "./picklists";

const STATUSES: PicklistOption[] = [
  { value: "dnd", label: "DND", color: "red", flags: { requires_reason: true } },
  { value: "cold", label: "Cold" },
];

describe("picklists", () => {
  it("labels and colours values the way the workspace set them", () => {
    expect(labelOf(STATUSES, "dnd")).toBe("DND");
    expect(colorOf(STATUSES, "dnd")).toBe("red");
    expect(colorOf(STATUSES, "cold")).toBe("gray");
  });

  it("falls back to a readable label for values the workspace no longer lists", () => {
    expect(labelOf(STATUSES, "reach_out_later")).toBe("Reach out later");
    expect(labelOf(STATUSES, null)).toBeNull();
  });

  it("reads behaviour from flags, not from hard-coded values", () => {
    expect(hasFlag(STATUSES, "dnd", "requires_reason")).toBe(true);
    expect(hasFlag(STATUSES, "cold", "requires_reason")).toBe(false);
    expect(filterOptions(STATUSES)).toEqual([
      { value: "dnd", label: "DND", color: "red" },
      { value: "cold", label: "Cold", color: undefined },
    ]);
  });
});
