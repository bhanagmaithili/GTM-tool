import { describe, expect, it } from "vitest";

import { answeredLabel } from "./answered";

describe("answeredLabel", () => {
  it("is one wording: answered, positive, negative, other", () => {
    expect(answeredLabel(5, 2, 0)).toBe("5 answered: 2 positive, 0 negative, 3 other");
    expect(answeredLabel(0, 0, 0)).toBe("0 answered: 0 positive, 0 negative, 0 other");
  });
});
