import { describe, expect, it } from "vitest";

import { rateText, stageLabel, tidyCaps, utc } from "./labels";

describe("stageLabel", () => {
  it("turns capitals into sentence case and keeps acronyms", () => {
    expect(stageLabel("DEMO DONE")).toBe("Demo done");
    expect(stageLabel("POC WIP")).toBe("POC WIP");
    expect(stageLabel("WORKSHOP/MSA")).toBe("Workshop/MSA");
    expect(stageLabel("Qualified Lead")).toBe("Qualified Lead");
    expect(stageLabel(null)).toBe("—");
  });
});

describe("tidyCaps", () => {
  it("sentence-cases stage names inside a sentence and leaves the rest", () => {
    expect(tidyCaps("DEMO DONE → QUALIFIED LEAD")).toBe("Demo done → Qualified lead");
    expect(tidyCaps("CLOSED WON on 12 Oct")).toBe("Closed won on 12 Oct");
    expect(tidyCaps("POC WIP → COMMERCIAL NEGOTIATION")).toBe("POC WIP → Commercial negotiation");
    expect(tidyCaps("+$80K")).toBe("+$80K");
    expect(tidyCaps("Created 12 Oct")).toBe("Created 12 Oct");
  });
});

describe("rateText", () => {
  it("puts the counts beside the rate", () => {
    expect(rateText({ hits: 3, of: 7, pct: 42.9 })).toBe("42.9% (3 of 7)");
    expect(rateText({ hits: 0, of: 0, pct: null })).toBe("—");
  });
});

describe("utc", () => {
  it("marks zone-less times as UTC and leaves zoned ones alone", () => {
    expect(utc("2026-10-27T09:30:00")).toBe("2026-10-27T09:30:00Z");
    expect(utc("2026-10-27T09:30:00Z")).toBe("2026-10-27T09:30:00Z");
    expect(utc("2026-10-27T09:30:00+05:30")).toBe("2026-10-27T09:30:00+05:30");
  });
});
