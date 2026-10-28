import { describe, expect, it } from "vitest";

import type { KnowledgeSource } from "@/shared/api/generated/model";
import { audienceLabel, briefState, isGoogleLink, toggleAudience } from "./knowledge";

const source = (overrides: Partial<KnowledgeSource>): KnowledgeSource =>
  ({ mode: "always", has_brief: true, brief_stale: false, ...overrides }) as KnowledgeSource;

describe("team knowledge helpers", () => {
  it("knows a Google Docs, Sheets, Slides or Drive link", () => {
    expect(isGoogleLink("https://docs.google.com/document/d/1ArVvb2UGcaB5K71fZ-BSGzEA-CrbbZuz9eMwVS2Bgwo/edit?tab=t.0")).toBe(true);
    expect(isGoogleLink("https://drive.google.com/open?id=1xHMHPNtAzscZGVw")).toBe(true);
    expect(isGoogleLink("https://example.com/document/d/1234567890")).toBe(false);
  });

  it("keeps everyone on its own, and falls back to it when the last role is cleared", () => {
    expect(toggleAudience(["everyone"], "sdr")).toEqual(["sdr"]);
    expect(toggleAudience(["sdr", "ae"], "everyone")).toEqual(["everyone"]);
    expect(toggleAudience(["sdr"], "sdr")).toEqual(["everyone"]);
    expect(audienceLabel(["sdr", "ae"])).toBe("SDRs, AEs");
  });

  it("says what Zippy does with a source", () => {
    expect(briefState(source({ mode: "lookup" })).label).toBe("Searched");
    expect(briefState(source({ has_brief: false })).label).toBe("Needs a summary");
    expect(briefState(source({ brief_stale: true })).label).toBe("Notes out of date");
    expect(briefState(source({})).label).toBe("Always in mind");
  });
});
