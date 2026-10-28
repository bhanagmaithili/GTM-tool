import { describe, expect, it } from "vitest";

import { emptyDealForm, missingFields } from "./dealForm";

describe("new deal form", () => {
  it("asks for everything the team relies on", () => {
    expect(missingFields(emptyDealForm(undefined), "DEMO SCHEDULED")).toEqual([
      "deal name", "account", "AE", "SDR", "meeting booked with", "meeting booked from", "date of meeting",
    ]);
  });

  it("lets a Marketing Lead deal wait for its meeting, but not for its source", () => {
    const form = { ...emptyDealForm(undefined, "new_stage_18", { id: "a", name: "Acme" }), ae: "u1", sdr: "u2", marketing: true, marketingSource: "events:" };
    expect(missingFields(form, "Marketing Lead (MQL)")).toEqual(["marketing source"]);
    expect(missingFields({ ...form, marketingSource: "events:SaaStr" }, "Marketing Lead (MQL)")).toEqual([]);
  });

  it("needs a marketing channel's option once the channel has some", () => {
    const channels = [
      { value: "linkedin_ads", label: "LinkedIn Ads", items: ["Q4 Lead Gen"] },
      { value: "google_ads", label: "Google Ads", items: [] },
    ];
    const form = { ...emptyDealForm(undefined, "mql", { id: "a", name: "Acme" }), ae: "u1", sdr: "u2", marketing: true, marketingSource: "linkedin_ads" };
    expect(missingFields(form, "Marketing Lead (MQL)", channels)).toEqual(["marketing source"]);
    expect(missingFields({ ...form, marketingSource: "linkedin_ads:Q4 Lead Gen" }, "Marketing Lead (MQL)", channels)).toEqual([]);
    expect(missingFields({ ...form, marketingSource: "google_ads" }, "Marketing Lead (MQL)", channels)).toEqual([]);
  });

  it("starts reps in their own slot", () => {
    const me = { id: "u1", role: "sdr" } as Parameters<typeof emptyDealForm>[0];
    expect(emptyDealForm(me)).toMatchObject({ sdr: "u1", ae: "" });
  });
});
