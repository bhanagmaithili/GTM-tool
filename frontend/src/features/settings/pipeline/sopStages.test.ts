import { describe, expect, it } from "vitest";

import type { StageDraft } from "./StageRow";
import { missingSopStages, SOP_STAGES, withSopStages } from "./sopStages";

const stage = (id: string, label: string, group: StageDraft["group"] = "active"): StageDraft => ({
  key: id,
  id,
  label,
  group,
  color: "gray",
  funnel: null,
  stall_days: null,
  probability: 0,
  rules: {},
  deals: 0,
  trashed: 0,
  built_in: false,
});
const pipeline = [stage("poc_done", "POC DONE"), stage("commercial_negotiation", "COMMERCIAL NEGOTIATION"), stage("closed_won", "CLOSED WON", "closed")];

describe("the SOP check", () => {
  it("finds the SOP stages the pipeline has no stage for", () => {
    expect(missingSopStages(pipeline).map((sop) => sop.step)).toEqual(["10", "11"]);
    expect(missingSopStages([...pipeline, stage("legal_review", "Legal & procurement")]).map((sop) => sop.step)).toEqual(["11"]);
    expect(missingSopStages([...pipeline, stage("x", "Infosec"), stage("y", "Deal desk")])).toEqual([]);
  });

  it("adds them in the SOP's order, before Commercial negotiation, as open MOFU stages", () => {
    let n = 0;
    const next = withSopStages(pipeline, SOP_STAGES, () => `new-${(n += 1)}`);
    expect(next.map((s) => s.label)).toEqual(["POC DONE", "INFOSEC / PROCUREMENT / LEGAL", "INTERNAL COMMERCIAL REVIEW", "COMMERCIAL NEGOTIATION", "CLOSED WON"]);
    expect(next[1]).toMatchObject({ key: "new-1", group: "active", funnel: "mofu", stall_days: 21, probability: 0.45 });
    expect(next[1].id).toBeUndefined();
  });

  it("goes before the closed stages when there's no Commercial negotiation", () => {
    const next = withSopStages([stage("poc_done", "POC DONE"), stage("won", "WON", "closed")], SOP_STAGES.slice(1), () => "k");
    expect(next.map((s) => s.label)).toEqual(["POC DONE", "INTERNAL COMMERCIAL REVIEW", "WON"]);
  });
});
