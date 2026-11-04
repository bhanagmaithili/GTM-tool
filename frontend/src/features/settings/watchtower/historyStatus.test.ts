import { describe, expect, it } from "vitest";

import type { HistoryRunView } from "@/shared/api/generated/model";
import { historyStatus } from "./historyStatus";

const run = (fields: Partial<HistoryRunView>) => ({ status: "done", test: false, batches_in: 0, batches_total: null, imported: 0, matched: 0, unmatched: 0, stop_reason: null, ...fields }) as HistoryRunView;

describe("historyStatus", () => {
  it("says where an import is", () => {
    expect(historyStatus(null)).toBe("Not requested");
    expect(historyStatus(run({ status: "running", batches_in: 3, batches_total: 10 }))).toBe("Running, 3 of 10");
    expect(historyStatus(run({ status: "stopped", stop_reason: "checkpoint" }))).toBe("Stopped: LinkedIn asked to check it's you");
    expect(historyStatus(run({ imported: 41, matched: 20, unmatched: 80 }))).toBe("Done: 41 messages from 20 people; 80 conversations dropped");
    expect(historyStatus(run({ status: "requested", test: true }))).toBe("Test: Requested, waiting for Watchtower");
  });
});
