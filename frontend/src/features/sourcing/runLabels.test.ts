import { describe, expect, it } from "vitest";

import type { RunRead } from "@/shared/api/generated/model";
import { linkParts, runFacts, runSummary } from "./runLabels";

const run = (fields: Partial<RunRead>): RunRead => ({ status: "succeeded", target_qualified: 5, counts: {}, ...fields }) as RunRead;

describe("run labels", () => {
  it("says how far a run got against its target", () => {
    expect(runSummary(run({ counts: { qualified_count: 4, rounds: 4 } }))).toBe("4 of 5 found, 4 rounds");
    expect(runSummary(run({ counts: { qualified_count: 1, rounds: 1 } }))).toBe("1 of 5 found, 1 round");
    expect(runSummary(run({ status: "queued" }))).toBe("Starts within a minute");
    expect(runSummary(run({ status: "failed" }))).toBe("Failed before finding anything");
  });

  it("shows only what a run reported", () => {
    const facts = runFacts(run({ counts: { researched_count: 10, qualified_count: 0, skipped_known_count: null, duration_sec: 540, sources_used: ["SRC-1", "SRC-2"] } }));
    expect(facts).toEqual([
      { label: "Researched", value: "10" },
      { label: "Qualified", value: "0" },
      { label: "Duration", value: "9 min" },
      { label: "Sources", value: "SRC-1, SRC-2" },
    ]);
  });

  it("makes links only of real web addresses", () => {
    expect(linkParts("Hiring · https://acme.com/jobs today")).toEqual([{ text: "Hiring · " }, { text: "https://acme.com/jobs", url: "https://acme.com/jobs" }, { text: " today" }]);
    expect(linkParts("javascript:alert(1)")).toEqual([{ text: "javascript:alert(1)" }]);
    expect(linkParts("Yext is buying Flamel.ai")).toEqual([{ text: "Yext is buying Flamel.ai" }]);
    expect(linkParts("no link")).toEqual([{ text: "no link" }]);
  });

  it("finds every address in a flattened list, and leaves the separators out of the links", () => {
    const urls = linkParts("https://a.example/one, Manager; https://b.example/two; see www.c.example/three.").flatMap((part) => part.url ?? []);
    expect(urls).toEqual(["https://a.example/one", "https://b.example/two", "https://www.c.example/three"]);
  });
});
