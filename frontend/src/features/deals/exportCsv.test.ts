import { describe, expect, it } from "vitest";

import type { DealCard, DealOptions } from "@/shared/api/generated/model";
import { dealsCsv } from "./exportCsv";

const options = { stages: [{ id: "poc_wip", label: "POC WIP", color: "teal", group: "active", probability: 0.3, stall_days: 14 }], healths: [{ value: "red", label: "Red" }] } as unknown as DealOptions;

const deal = {
  id: "d1", name: "=Acme - Beacon", stage: "poc_wip", account: { id: "a1", name: "Acme" }, value: 45000, currency: "USD",
  owner: { id: "u1", name: "Ana AE" }, sdr: null, priority: "P0", health: "red", health_score: 42, close_date_est: "2026-11-02",
  close_date: null, days_in_stage: 12, stalled: false, stall_threshold_days: 14, next_step: "Send MSA", next_step_updated_at: null,
  next_step_due_at: null, tags: ["expansion", "q4"], contact_count: 2, last_activity_at: "2026-10-20T10:00:00Z", engagement: null,
  commit: true, meddpicc_score: 50, forecast_category: "best_case", source: null, geography: "US", region: "America",
  is_marketing_lead: false, marketing_source: null, use_case: [], created_at: "2026-09-01T00:00:00Z", updated_at: "2026-10-20T00:00:00Z",
} as DealCard;

describe("deals CSV", () => {
  it("writes labels and keeps formulas inert", () => {
    const [header, line] = dealsCsv([deal], options).split("\r\n");
    expect(header.startsWith("Deal Name,Company,Stage,Value")).toBe(true);
    expect(header).not.toContain("Health");
    expect(line.startsWith("'=Acme - Beacon,Acme,POC WIP,45000,USD,Ana AE")).toBe(true);
    expect(line).toContain("America");
    expect(line).toContain("expansion; q4");
    expect(line).toContain("best case");
  });
});
