import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { TeamMember } from "@/shared/api/generated/model";
import { SdrRollup } from "./SdrRollup";

const api = vi.hoisted(() => ({ scorecards: vi.fn(), overdue: vi.fn() }));
vi.mock("@/shared/api/legacyAnalytics", () => ({ scorecards: api.scorecards }));
vi.mock("@/shared/api/generated/my-day/my-day", () => ({ getOverdue: api.overdue, getGetOverdueQueryKey: (params: unknown) => ["overdue", params] }));

const team = [
  { id: "b", name: "Bea", role: "sdr" },
  { id: "a", name: "Ada", role: "sdr" },
  { id: "c", name: "Cy", role: "ae" },
] as TeamMember[];

describe("the SDRs-this-week table", () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    api.scorecards.mockReset().mockResolvedValue([
      { rep_id: "a", metrics: [{ key: "calls_made", label: "Calls", value: 12, target: 40, attainment: 0.3, rag: "red" }] },
      { rep_id: "b", metrics: [{ key: "calls_made", label: "Calls", value: 30, target: null, attainment: null, rag: null }] },
    ]);
    api.overdue.mockReset().mockResolvedValue([{ person_id: "a", overdue: 7 }, { person_id: "b", overdue: 0 }]);
  });

  it("fills the whole table from two calls, one for the numbers and one for the overdue counts", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <SdrRollup team={team} />
      </QueryClientProvider>,
    );
    await vi.advanceTimersByTimeAsync(2100);
    await waitFor(() => expect(screen.getByText("12 / 40")).toBeTruthy());
    expect(screen.getByText("30")).toBeTruthy();
    expect(screen.getByText("7")).toBeTruthy();
    expect(api.scorecards).toHaveBeenCalledTimes(1);
    expect(api.scorecards).toHaveBeenCalledWith(["a", "b"], "week", ["calls_made", "calls_connected", "emails_sent", "linkedin_whatsapp_touches", "demos_booked"]);
    expect(api.overdue).toHaveBeenCalledTimes(1);
  });
});
