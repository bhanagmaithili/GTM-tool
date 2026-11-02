import { describe, expect, it } from "vitest";

import { messageRows } from "./reach";

describe("messageRows", () => {
  it("fits the whole message, counting long lines as they wrap", () => {
    expect(messageRows("Hi Dana,\n\nShort.\n\nBest,\nSam", 3)).toBe(7);
    expect(messageRows(`Hi Dana,\n\n${"word ".repeat(40)}`, 3)).toBe(6);
  });

  it("stays within what the box was given", () => {
    expect(messageRows("", 8)).toBe(8);
    expect(messageRows(null, 8)).toBe(8);
    expect(messageRows("line\n".repeat(50), 8)).toBe(18);
    expect(messageRows("line\n".repeat(50), 7, 14)).toBe(14);
  });
});
