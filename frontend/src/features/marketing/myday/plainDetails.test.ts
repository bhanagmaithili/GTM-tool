import { describe, expect, it } from "vitest";

import { plainDetails } from "./plainDetails";

describe("plainDetails", () => {
  it("hides the import's bookkeeping lines and keeps the words", () => {
    expect(plainDetails("Type: task\nOwner (from the backlog): Asha\nSource: D1 7.2 item 3\nWrite the brief for Pillar pages")).toBe("Write the brief for Pillar pages");
    expect(plainDetails("Type: task")).toBeNull();
    expect(plainDetails(null)).toBeNull();
  });
});
