import { describe, expect, it } from "vitest";

import { checkerLine } from "./checkerWords";

const rows = (fail: number, warn: number, pass: number) => [...Array(fail).fill({ result: "fail" }), ...Array(warn).fill({ result: "warn" }), ...Array(pass).fill({ result: "pass" })];

describe("checkerLine", () => {
  it("says the same words as the server's checker_words.line, on the same cases", () => {
    expect(checkerLine("fail", rows(3, 0, 8))).toBe("Checker: 3 of 11 checks failed");
    expect(checkerLine("fail", rows(2, 1, 1))).toBe("Checker: 2 of 4 checks failed");
    expect(checkerLine("flag", rows(0, 1, 10))).toBe("Checker: 1 of 11 checks flagged");
    expect(checkerLine("pass", rows(0, 0, 11))).toBe("Checker: all 11 passed");
    expect(checkerLine("pass", [])).toBe("Checker: passed");
    expect(checkerLine("fail", [])).toBe("Checker: failed");
    expect(checkerLine("flag", [])).toBe("Checker: flagged");
    expect(checkerLine(null, [])).toBe("Checker: not run yet");
    expect(checkerLine(undefined, rows(1, 0, 1))).toBe("Checker: not run yet");
    expect(checkerLine("fail", rows(1, 0, 0))).toBe("Checker: 1 of 1 check failed");
  });
});
