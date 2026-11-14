import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import PartnerAnalyticsPage from "./PartnerAnalyticsPage";
import PartnerPlanPage from "./PartnerPlanPage";

const api = vi.hoisted(() => ({
  analytics: {
    window_days: 90, sourced: 14, approved: 6,
    stages: [
      { stage: "p_identified", label: "IDENTIFIED", group: "active", deals: 3, value: 0 },
      { stage: "p_signed", label: "SIGNED", group: "active", deals: 1, value: 60000 },
      { stage: "p_not_a_fit", label: "NOT A FIT", group: "closed", deals: 2, value: 0 },
    ],
    milestones: [
      { key: "first_meeting", label: "Meeting done", reached: 4, now: 2 },
      { key: "pilot_live", label: "Pilot live", reached: 1, now: 1 },
      { key: "signed", label: "Signed", reached: 1, now: 1 },
      { key: "enabled", label: "Enabled", reached: 0, now: 0 },
      { key: "active", label: "Active", reached: 0, now: 0 },
    ],
    sales_deals_by_role: [{ role: "sourced", open_deals: 1, open_value: 80000, won_deals: 1, won_value: 100000 }],
    by_partner: [{ partner: "Devsinc", sourced: 1, influenced: 0, co_sell: 0, open_value: 80000, won_value: 100000 }],
    target: { target_arr: 1180000, target_deals: 32, period_start: "2026-11-01", period_end: "2027-07-31", attained_arr: 160000, attained_deals: 2, pace_arr: 21000 },
  },
  plan: {
    target_arr: 1180000, target_deals: 32, period_start: "2026-11-01", period_end: "2027-07-31", attained_arr: 160000, attained_deals: 2, pct_arr: 0.1356, pace_arr: 21000, on_pace: true,
    deals: [{ deal_id: "d1", name: "Globex - Beacon", kind: "sourced", partner: "Devsinc", stage: "closed_won", arr: 100000, on: "2026-12-05" }], how_we_count: "Counts closed-won sales deals a partner sourced or co-sold.",
  },
}));

vi.mock("@/shared/api/generated/analytics/analytics", () => ({
  useGetAnalyticsPartners: () => ({ data: api.analytics, isLoading: false, error: null, refetch: vi.fn() }),
  useGetAnalyticsPartnerCloseDate: () => ({ data: undefined, isLoading: true, error: null, refetch: vi.fn() }),
}));
vi.mock("@/shared/api/generated/plan/plan", () => ({ useGetPartnerPlan: () => ({ data: api.plan, isLoading: false, error: null, refetch: vi.fn() }) }));

describe("Partnerships analytics and plan (spec 46.9)", () => {
  it("analytics shows sourced and approved, the stages, what partners brought in and the target", () => {
    render(<MemoryRouter><TooltipProvider><PartnerAnalyticsPage /></TooltipProvider></MemoryRouter>);
    expect(screen.getByText("Partners sourced")).toBeTruthy();
    expect(screen.getByText("14")).toBeTruthy();
    expect(screen.getByText("Sourced by a partner")).toBeTruthy();
    expect(screen.getByText("Devsinc")).toBeTruthy();
    expect(screen.getByText(/% of the target/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open Plan" }).getAttribute("href")).toBe("/partners/plan");
  });

  it("plan shows the one team target, how far the team is, and the deals that count", () => {
    render(<MemoryRouter><TooltipProvider><PartnerPlanPage /></TooltipProvider></MemoryRouter>);
    expect(screen.getByText(/new ARR from 32 deals/)).toBeTruthy();
    expect(screen.getByText("On pace")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Globex - Beacon" }).getAttribute("href")).toBe("/deals/d1");
    expect(screen.getByText(/Partner-sourced sale · Devsinc/)).toBeTruthy();
    expect(screen.getByText(/No per-person split yet/)).toBeTruthy();
  });
});
