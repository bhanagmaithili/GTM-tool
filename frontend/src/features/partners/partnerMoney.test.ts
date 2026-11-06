import { describe, expect, it } from "vitest";

import { partnerMoney } from "./partnerMoney";

describe("partnerMoney", () => {
  it("shows the $1.18M target exactly and keeps smaller figures compact", () => {
    expect(partnerMoney(1_180_000)).toBe("$1.18M");
    expect(partnerMoney(2_000_000)).toBe("$2M");
    expect(partnerMoney(45_000)).toBe("$45K");
  });
});
