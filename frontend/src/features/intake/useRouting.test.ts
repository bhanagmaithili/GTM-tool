import { describe, expect, it } from "vitest";

import { guessWhere } from "./useRouting";

describe("guessWhere", () => {
  it("guesses where a new company is based from the form, for the approver to confirm", () => {
    expect(guessWhere("United States")).toBe("us");
    expect(guessWhere(" USA ")).toBe("us");
    expect(guessWhere("India")).toBe("outside_us");
    expect(guessWhere(null)).toBe("");
  });
});
