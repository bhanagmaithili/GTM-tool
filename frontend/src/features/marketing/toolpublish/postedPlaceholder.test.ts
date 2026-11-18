import { describe, expect, it } from "vitest";

import { postedPlaceholder } from "./labels";

describe("postedPlaceholder", () => {
  it("fits where the piece goes", () => {
    expect(postedPlaceholder({ kind: "video", channel: null })).toBe("https://www.youtube.com/watch?v=...");
    expect(postedPlaceholder({ kind: "post", channel: "YouTube (Shorts)" })).toBe("https://www.youtube.com/watch?v=...");
    expect(postedPlaceholder({ kind: "post", channel: "LinkedIn (founder)" })).toBe("https://www.linkedin.com/posts/...");
    expect(postedPlaceholder({ kind: "newsletter", channel: null })).toBe("https://...");
  });
});
