import { describe, expect, it } from "vitest";

import { columnsForPersona, isMarketing } from "./accountColumns";
import type { AccountsPersona } from "./persona";

const shown = (persona: AccountsPersona) => columnsForPersona(persona).filter((column) => !column.defaultHidden).map((column) => column.label);

describe("columnsForPersona", () => {
  const core = ["Account", "Intent", "Status", "Team", "Assigned", "People", "Outreach"];

  it("keeps reps and leaders to the seven that answer who to work (Assigned: how recently it became theirs)", () => {
    expect(shown("sdr")).toEqual(core);
    expect(shown("ae")).toEqual(core);
    expect(shown("lead")).toEqual(core);
  });

  it("adds Added for reviewers and Channel for marketing", () => {
    expect(shown("ops")).toEqual([...core, "Added"]);
    expect(shown("marketing")).toEqual(expect.arrayContaining(["Channel", "Added"]));
  });

  it("keeps the old and empty fields in the picker only", () => {
    for (const persona of ["sdr", "ae", "ops", "lead", "marketing"] as const) {
      for (const label of ["Fit", "Signals", "Disposition", "Lane", "Last touch"]) expect(shown(persona)).not.toContain(label);
    }
    expect(columnsForPersona("sdr").map((column) => column.label)).toEqual(expect.arrayContaining(["Fit", "Signals", "Disposition", "Lane"]));
  });
});

describe("the Marketing badge", () => {
  it("marks a marketing-only account, a shared one and one with a marketing channel, as Coupa after its merge (Verify, 5 Nov)", () => {
    expect(isMarketing({ lead_origin: "marketing", shared: false, marketing_channel: null })).toBe(true);
    expect(isMarketing({ lead_origin: null, shared: true, marketing_channel: null })).toBe(true);
    expect(isMarketing({ lead_origin: null, shared: false, marketing_channel: "events" })).toBe(true);
    expect(isMarketing({ lead_origin: null, shared: false, marketing_channel: null })).toBe(false);
  });
});
