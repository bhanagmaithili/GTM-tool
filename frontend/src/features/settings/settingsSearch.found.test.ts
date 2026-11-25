import { describe, expect, it } from "vitest";

import { SECTIONS } from "./sections";
import { searchSettings, settingsUrl } from "./settingsSearch";
import { STATIC_SETTINGS } from "./staticSettings";

/** Settings whose label is passed to a helper component, chosen between two texts, or taken from a fixed list: the index builder reads those too (25 Nov 2026). */
const open = (query: string, title: string) => {
  const hit = searchSettings(SECTIONS, query, 100, STATIC_SETTINGS, true).find((item) => item.kind !== "section" && item.title === title);
  return hit && { section: hit.section.key, card: hit.card, url: settingsUrl(hit) };
};

describe("settings found by search that the index builder used to miss", () => {
  it.each([
    ["dials a month", "Dials a month", "plan", "SDR plan", "/settings/plan?find=dials-a-month&in=sdr-plan"],
    ["pipeline coverage", "Pipeline coverage", "plan", "AE plan", "/settings/plan?find=pipeline-coverage&in=ae-plan"],
    ["1 gbp in usd", "1 GBP in USD", "plan", "Calendar and rules", "/settings/plan?find=1-gbp-in-usd&in=calendar-and-rules"],
    ["backlog floor", "Backlog floor", "agents", "Exclusion windows", "/settings/agents?find=backlog-floor&in=exclusion-windows"],
    ["word limit email", "Word limit: Email", "outreach", "Writing rules", "/settings/outreach?find=word-limit-email&in=writing-rules"],
    ["demo request", "Demo request", "routing", "Marketing sequences by lead type", "/settings/routing?find=demo-request&in=marketing-sequences-by-lead-type"],
    ["as of", "As of", "reports", "Run a report", "/settings/reports?find=as-of&in=run-a-report"],
  ])("%s opens its own card in %s", (query, title, section, card, url) => {
    expect(open(query, title)).toEqual({ section, card, url });
  });

  it("finds each report's own card, the US and India pod reports from the page and the two weekly ones from the static list", () => {
    for (const name of ["US pod call report", "India pod call report", "Weekly CRM digest", "Team activity report"]) {
      const hit = searchSettings(SECTIONS, name, 100, STATIC_SETTINGS, true).find((item) => item.kind === "card" && item.title === name);
      expect(hit?.section.key, name).toBe("reports");
      expect(hit && settingsUrl(hit)).toBe(`/settings/reports?find=${name.toLowerCase().replace(/ /g, "-")}`);
    }
  });

  it("does not list a dialog's question as a setting", () => {
    expect(searchSettings(SECTIONS, "revoke the service token", 100, STATIC_SETTINGS, true).some((hit) => hit.kind === "card" && hit.title === "Revoke the service token?")).toBe(false);
  });
});
