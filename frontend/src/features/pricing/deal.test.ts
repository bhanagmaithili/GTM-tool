import { describe, expect, it } from "vitest";

import { classScale, compareOptions, dealTotal, hourLimits } from "./deal";
import { price, type Band, type PackageKey, type PricingInputs } from "./pricing";

function inputs(people: Partial<Record<Band, number>>, implementations: number | null, packages: PackageKey[], hoursOverride: PricingInputs["hoursOverride"] = {}): PricingInputs {
  return { people: { onshore: 0, nearshore: 0, offshore: 0, ...people }, loadedCost: { onshore: null, nearshore: null, offshore: null }, implementations, option: "capacity", packages, hoursOverride };
}

describe("hour limits", () => {
  it("are the last hours each floor status allows, and those hours really get it (test 1: 6,880 hrs)", () => {
    expect(hourLimits(6880)).toEqual({ noApproval: 9170, withApproval: 11000 });
    const at = (hours: number) => price(inputs({ onshore: 25 }, 150, ["P1"], { P1: hours }))!.packages[0].floor?.status;
    expect([at(9170), at(9180), at(11000), at(11010)]).toEqual(["ok", "approval", "approval", "not_allowed"]);
  });
});

describe("option comparison", () => {
  it("prices each package under all three options with the same rules (test 1)", () => {
    const [p1] = compareOptions(inputs({ onshore: 25 }, 150, ["P1"]));
    expect([p1.fees, p1.hours, p1.tokensBillions.toFixed(2)]).toEqual([{ capacity: 137500, token: 137500, byom: 96500 }, 6880, "4.58"]);
  });
});

describe("deal total", () => {
  it("counts the bundle once, leaving out modules it already covers, and adds add-ons on top (team of test 1)", () => {
    const result = price(inputs({ onshore: 25 }, 150, ["P1", "P2_OLLIE", "P4_PRESALES"]))!;
    expect(dealTotal(result.packages)).toEqual({ counted: ["P1", "P4_PRESALES"], coveredByBundle: ["P2_OLLIE"], annual: 137500 + 41500, setupLow: 30000 + 10500, setupHigh: 45000 + 10500 });
  });
  it("sums modules bought without the bundle (test 9 and 11's team)", () => {
    const result = price(inputs({ onshore: 30, nearshore: 20 }, 200, ["P2_OLLIE", "P3_CONFIG", "P3_TESTING", "P3_MIGRATION"]))!;
    expect(dealTotal(result.packages).annual).toBe(301000);
  });
});

describe("class scale", () => {
  it("marks the class the ratio falls in, and Standard when implementations are blank", () => {
    expect(classScale(1.5).current).toBe(1);
    expect(classScale(8).current).toBe(3);
    expect(classScale(40).current).toBe(4);
    expect(classScale(null).current).toBe(2);
  });
});
