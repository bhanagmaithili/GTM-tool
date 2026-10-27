import { describe, expect, it } from "vitest";

import { eachLimited } from "./eachLimited";

describe("eachLimited", () => {
  it("runs every item, never more than the limit at once, and counts failures", async () => {
    let running = 0;
    let peak = 0;
    const result = await eachLimited([1, 2, 3, 4, 5, 6, 7], 3, async (n) => {
      running += 1;
      peak = Math.max(peak, running);
      await new Promise((resolve) => setTimeout(resolve, 1));
      running -= 1;
      if (n % 3 === 0) throw new Error("nope");
    });
    expect(result).toEqual({ done: 5, failed: 2 });
    expect(peak).toBe(3);
  });

  it("does nothing for no items", async () => {
    expect(await eachLimited([], 4, async () => undefined)).toEqual({ done: 0, failed: 0 });
  });
});
