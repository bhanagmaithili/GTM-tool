// The build spec's acceptance tests (§9), with the default config.
import { describe, expect, it } from "vitest";

import { fairUse, range, setup, summary, tokens } from "./format";
import { price, split, type Band, type PackageKey, type PricingInputs, type PricingOption } from "./pricing";

function inputs(people: Partial<Record<Band, number>>, implementations: number | null, packages: PackageKey[] = ["P1"], option: PricingOption = "capacity",
                hoursOverride: PricingInputs["hoursOverride"] = {}): PricingInputs {  // prettier-ignore
  return {
    people: { onshore: 0, nearshore: 0, offshore: 0, ...people },
    loadedCost: { onshore: null, nearshore: null, offshore: null },
    implementations, option, packages, hoursOverride,
  };
}

function p1(people: Partial<Record<Band, number>>, implementations: number | null) {
  const result = price(inputs(people, implementations))!;
  const p = result.packages[0];
  return [result.team.className, p.annualFee, p.includedHours, Math.round((p.shareOfCapacity ?? 0) * 100), range(p.range), result.team.pitch, setup(p.setup)];
}

describe("9.1 P1 bundle", () => {
  it.each([
    [1, { onshore: 25 }, 150, ["Standard", 137500, 6880, 20, "$130K – $145K", "Hours", "$30–45K"]],
    [2, { onshore: 8, offshore: 17 }, 100, ["Standard", 60000, 3640, 11, "$60K – $65K", "Capacity", "$30–45K"]],
    [3, { onshore: 50 }, 50, ["Very complex", 344000, 13750, 20, "$300K and above", "Hours", "$75–100K"]],
    [4, { onshore: 15, offshore: 35 }, 200, ["Standard", 107000, 6580, 10, "$100K – $115K", "Capacity", "$30–45K"]],
    [5, { onshore: 15, nearshore: 35 }, 400, ["Light", 198000, 11830, 18, "$185K – $210K", "Hours", "$15–25K"]],
    [6, { onshore: 100 }, 300, ["Standard", 550000, 27500, 20, "$300K and above", "Hours", "$30–45K"]],
    [7, { onshore: 30, offshore: 70 }, 150, ["Complex", 267500, 13150, 10, "$250K – $285K", "Capacity", "$50–75K"]],
  ] as const)("test %i", (_n, people, impl, expected) => {
    expect(p1(people, impl)).toEqual(expected);
  });

  it("marks the minimum, which scales the hours up with it", () => {
    expect(price(inputs({ onshore: 8, offshore: 17 }, 100))!.packages[0].atMinimum).toBe(true);
  });
});

describe("9.2 pricing options (team from test 1)", () => {
  it("Token keeps the fee and shows the allowance in tokens", () => {
    const p = price(inputs({ onshore: 25 }, 150, ["P1"], "token"))!.packages[0];
    expect([p.annualFee, p.includedHours, fairUse(p)]).toEqual([137500, null, "4.58B tokens"]);
  });
  it("BYOM takes 30% off, rounded to $500, has no limit, and keeps the setup", () => {
    const p = price(inputs({ onshore: 25 }, 150, ["P1"], "byom"))!.packages[0];
    expect([p.annualFee, fairUse(p), setup(p.setup)]).toEqual([96500, "No limit: client pays its own model costs", "$30–45K"]);
  });
  it("a $300,000 contract buys 10.00B tokens", () => {
    expect(tokens((300000 * 0.2) / 6 / 1000)).toBe("10.00B tokens");
  });
});

describe("9.3 modules", () => {
  const fee = (people: Partial<Record<Band, number>>, impl: number, key: PackageKey) => {
    const p = price(inputs(people, impl, [key]))!.packages[0];
    return [p.annualFee, setup(p.setup)];
  };
  it("8: P3 Configuration for 30 nearshore", () => expect(fee({ nearshore: 30 }, 90, "P3_CONFIG")).toEqual([34500, "$20–25K"]));
  it("9: P3 Configuration rounds $80,850 to $81,000", () => expect(fee({ onshore: 30, nearshore: 20 }, 200, "P3_CONFIG")).toEqual([81000, "$20–25K"]));
  it("10: the P1 bundle for the same team", () => expect(fee({ onshore: 30, nearshore: 20 }, 200, "P1")).toEqual([231000, "$30–45K"]));
  it("11: all four modules cost about 30% more than the bundle", () => {
    const result = price(inputs({ onshore: 30, nearshore: 20 }, 200, ["P2_OLLIE", "P3_CONFIG", "P3_TESTING", "P3_MIGRATION"]))!;
    expect(result.packages.map((p) => p.annualFee)).toEqual([58000, 81000, 92500, 69500]);
    expect(result.bundle?.separately).toEqual({ total: 301000, percentMore: 30 });
    expect(range(result.bundle!.p1Range)).toBe("$215K – $245K");
  });
  it("12: P2 Ollie's setup is 25% of its fee", () => expect(fee({ onshore: 25 }, 150, "P2_OLLIE")).toEqual([34500, "$8,500"]));
  it("13: P4 is an add-on, left out of the bundle comparison", () => {
    const result = price(inputs({ onshore: 25 }, 150, ["P4_PRESALES", "P2_OLLIE"]))!;
    const p4 = result.packages.find((p) => p.key === "P4_PRESALES")!;
    expect([p4.annualFee, setup(p4.setup), p4.addOn]).toEqual([41500, "$10,500", true]);
    expect(result.bundle?.addOns).toEqual(["P4_PRESALES"]);
    expect(result.bundle?.separately).toBeNull();
  });
});

describe("9.4 floors (team from test 1, 6,880 hrs at $19.99)", () => {
  it.each([
    [9000, "15.28", "ok"],
    [10500, "13.10", "approval"],
    [11500, "11.96", "not_allowed"],
  ] as const)("%i hours → $%s/hr, %s", (hours, rate, status) => {
    const p = price(inputs({ onshore: 25 }, 150, ["P1"], "capacity", { P1: hours }))!.packages[0];
    expect([p.floor?.status, p.floor?.newPricePerHour.toFixed(2), p.floor?.defaultPricePerHour.toFixed(2), p.includedHours, p.annualFee]).toEqual([status, rate, "19.99", hours, 137500]);
  });
  it("an override at or under the standard hours is ignored", () => {
    const p = price(inputs({ onshore: 25 }, 150, ["P1"], "capacity", { P1: 6000 }))!.packages[0];
    expect([p.floor?.status, p.includedHours]).toEqual(["ignored", 6880]);
  });
});

describe("9.5 behaviour", () => {
  it("needs at least one person", () => expect(price(inputs({}, 10))).toBeNull());
  it("blank implementations assume Standard, with no uplift", () => {
    const t = price(inputs({ onshore: 50 }, null))!.team;
    expect([t.className, t.classAssumed, t.uplift]).toEqual(["Standard", true, 1]);
  });
  it("a Capacity pitch shows the Token and BYOM fees beside the Capacity fee", () => {
    expect(price(inputs({ onshore: 15, offshore: 35 }, 200))!.packages[0].alternatives).toEqual({ token: 107000, byom: 75000 });
    expect(price(inputs({ onshore: 25 }, 150))!.packages[0].alternatives).toBeNull();
  });
  it("shows the hiring comparison", () => expect(price(inputs({ onshore: 25 }, 150))!.packages[0].extraPeople).toBe(5.1));
});

describe("quick entry and the summary", () => {
  it("rounds onshore down and gives the rest to the other band", () => {
    expect(split(25, { onshore: 30, nearshore: 0, offshore: 70 })).toEqual({ onshore: 7, nearshore: 0, offshore: 18 });
    expect(split(25, { onshore: 100, nearshore: 0, offshore: 0 })).toEqual({ onshore: 25, nearshore: 0, offshore: 0 });
  });
  it("writes the CRM note the spec shows", () => {
    const i = inputs({ onshore: 15, offshore: 35 }, 200);
    expect(summary(i, price(i)!)).toBe(
      "Team: 50 (15 onshore, 35 offshore) · 200 implementations/yr · Standard\nOption: Capacity\n" +
        "P1 bundle: quote $100K – $115K · exact $107,000 · 6,580 hrs · setup $30–45K · pitch: Capacity",
    );
  });
});
