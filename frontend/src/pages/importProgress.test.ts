import { describe, expect, it } from "vitest";
import type { ProspectingBatch } from "../lib/api";
import { enrichmentProgress } from "./importProgress";

const batch = (statuses: string[], extra: Partial<ProspectingBatch> = {}): ProspectingBatch => ({
  batch_id: "b1",
  created_at: "",
  total: statuses.length,
  created: statuses.length,
  skipped: 0,
  failed: 0,
  failed_rows: [],
  companies: statuses.map((status, i) => ({ domain: `d${i}.com`, company_id: `c${i}`, task_id: `t${i}`, status })),
  completed_enrichments: statuses.filter((s) => s === "success").length,
  ...extra,
});

describe("enrichmentProgress", () => {
  it("finishes when every task succeeded or failed", () => {
    expect(enrichmentProgress(batch(["success", "failure", "success"]))).toEqual({ total: 3, finished: 3, failed: 1, done: true });
  });

  it("keeps polling while tasks are pending or running", () => {
    expect(enrichmentProgress(batch(["success", "pending", "started"])).done).toBe(false);
  });

  it("falls back to completed_enrichments when tasks aren't listed", () => {
    expect(enrichmentProgress(batch([], { created: 2, completed_enrichments: 2 })).done).toBe(true);
    expect(enrichmentProgress(batch([], { created: 2, completed_enrichments: 1 })).done).toBe(false);
  });
});
