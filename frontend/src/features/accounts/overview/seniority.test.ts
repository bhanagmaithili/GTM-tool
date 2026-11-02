import { describe, expect, it } from "vitest";

import { isSenior } from "./seniority";

describe("isSenior", () => {
  it.each(["VP Professional Services", "Vice President, Delivery", "SVP Customer Success", "EVP Operations", "Chief Customer Officer", "COO", "Head of Onboarding", "Director of Implementation", "Senior Director, PS"])("%s is senior", (title) => {
    expect(isSenior(title)).toBe(true);
  });

  it.each(["Implementation Manager", "Project Coordinator", "Solutions Consultant", "Vpn Engineer", "", null, undefined])("%s isn't", (title) => {
    expect(isSenior(title)).toBe(false);
  });
});
