import { afterEach, describe, expect, it, vi } from "vitest";

import { canMoveSide, motionName, setLeadSide, sideLabel } from "./side";

const api = vi.hoisted(() => ({ fetch: vi.fn() }));
vi.mock("@/shared/api/http", () => ({ apiFetch: api.fetch }));

describe("lead side", () => {
  afterEach(() => api.fetch.mockReset());

  it("labels a lead by side and motion, and says nothing for a lead nobody asked about", () => {
    expect(sideLabel({ side: "partnership", motion: "M3" })).toBe("Partnership · M3 SI partners");
    expect(sideLabel({ side: "sales", motion: "M2" })).toBe("Sales · M2 Mid-market & SMB");
    expect(sideLabel({ side: "unclear", motion: null })).toBe("Unclear");
    expect(sideLabel({ side: null })).toBeNull();
    expect(motionName("M9")).toBe("M9");
  });

  it("offers Which side? only to approvers, on a lead still waiting", () => {
    expect(canMoveSide({ status: "pending" }, true)).toBe(true);
    expect(canMoveSide({ status: "pending" }, false)).toBe(false);
    expect(canMoveSide({ status: "accepted" }, true)).toBe(false);
  });

  it("posts the side with its default motion, and no motion for Unclear", async () => {
    await setLeadSide("l1", "partnership");
    await setLeadSide("l2", "sales", "M4");
    await setLeadSide("l3", "unclear");
    const bodies = api.fetch.mock.calls.map(([url, init]) => [url, JSON.parse(init.body)]);
    expect(bodies).toEqual([
      ["/api/v2/intake/leads/l1/side", { side: "partnership", motion: "M3" }],
      ["/api/v2/intake/leads/l2/side", { side: "sales", motion: "M4" }],
      ["/api/v2/intake/leads/l3/side", { side: "unclear" }],
    ]);
  });
});
