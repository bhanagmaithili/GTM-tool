import { describe, expect, it } from "vitest";

import type { FunnelRow } from "@/shared/api/generated/model";
import { funnelColumns } from "./funnelColumns";

const row = { key: "k", label: "L", sent: 10, replies: 3, positive: 1, negative: 1, other: 1, meetings: 0, meetings_at_account: 0, dials: 0, connected: 0, uses_calls: false, reached: 7 } as FunnelRow;

describe("the campaign funnel columns", () => {
  it("shows who was reached and, on a campaign row only, who is in it now", () => {
    const columns = funnelColumns(20);
    expect(columns.find((c) => c.key === "reached")?.value(row)).toBe(7);
    const active = columns.find((c) => c.key === "active");
    expect(active?.value(row)).toBeNull();
    expect(active?.value({ ...row, id: "c1", active: 4 } as FunnelRow)).toBe(4);
  });
});
