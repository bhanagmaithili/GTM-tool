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
  funnel: {
    window_days: 90,
    accounts: { total: 9, added: 4, with_open_deal: 3, without_ae: 2, without_sdr: 5, by_status: [{ key: "active", label: "active", count: 7 }, { key: "not_a_fit", label: "not_a_fit", count: 2 }], by_tier: [{ key: "A", label: "A", count: 3 }], by_ae: [{ key: "Ada", label: "Ada", count: 7 }], by_sdr: [] },
    prospecting: { people: 30, found: 12, found_waiting: 5, found_approved: 6, found_rejected: 1, accounts_with_people: 6, accounts_without_people: 3, with_email: 25, with_phone: 4, with_linkedin: 20, do_not_contact: 1 },
    outreach: {
      total: { key: "all", label: "All outreach", sent: 40, replies: 5, positive: 2, negative: 1, dials: 6, connected: 3 }, campaigns: 2,
      by_channel: [{ key: "email", label: "Email", sent: 40, replies: 5, positive: 2, negative: 1, dials: 0, connected: 0 }],
      by_rep: [{ key: "r1", label: "Ada Rep", sent: 40, replies: 5, positive: 2, negative: 1, dials: 6, connected: 3 }],
    },
    meetings: { booked: 3, held: 1, no_show: 1, upcoming: 1, unassigned: 1, by_ae: [{ key: "a", label: "Ada", booked: 2, held: 1, no_show: 1, upcoming: 0 }, { key: "none", label: "Unassigned", booked: 1, held: 0, no_show: 0, upcoming: 1 }] },
    deals: {
      open: 47, open_value: 0, stuck: 1, groups: {},
      by_rep: [{ key: "a", label: "Ada", early: 40, pilot: 3, signed: 1, closed: 2, open_value: 0, stuck: 1 }],
      cycle: [{ stage: "p_identified", label: "IDENTIFIED", moves: 2, median_days: 9, average_days: 9 }],
      stuck_deals: [{ deal_id: "d9", name: "Stuck partner", stage: "p_pilot_live", label: "PILOT LIVE", days: 40, limit: 30, owner: "Ada", value: 0 }],
    },
  },
  plan: {
    target_arr: 1180000, target_deals: 32, period_start: "2026-11-01", period_end: "2027-07-31", attained_arr: 160000, attained_deals: 2, pct_arr: 0.1356, pace_arr: 21000, on_pace: true,
    deals: [{ deal_id: "d1", name: "Globex - Beacon", kind: "sourced", partner: "Devsinc", stage: "closed_won", arr: 100000, on: "2026-12-05" }], how_we_count: "Counts closed-won sales deals a partner sourced or co-sold.",
  },
}));

vi.mock("@/shared/api/generated/analytics/analytics", () => ({
  useGetAnalyticsPartners: () => ({ data: api.analytics, isLoading: false, error: null, refetch: vi.fn() }),
  useGetAnalyticsPartnerFunnel: () => ({ data: api.funnel, isLoading: false, error: null, refetch: vi.fn() }),
  useGetAnalyticsPartnerCloseDate: () => ({ data: undefined, isLoading: true, error: null, refetch: vi.fn() }),
}));
vi.mock("@/features/analytics/campaigns/CampaignsTab", () => ({ CampaignsTab: ({ scope }: { scope: { windowDays: number } }) => <p>Campaign funnel for {scope.windowDays} days</p> }));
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

  it("analytics walks the funnel in order: accounts, prospecting, outreach, meetings, deals", () => {
    render(<MemoryRouter><TooltipProvider><PartnerAnalyticsPage /></TooltipProvider></MemoryRouter>);
    const titles = ["Accounts", "Prospecting", "Outreach", "Meetings", "Deals"].map((title) => screen.getByRole("heading", { name: title }));
    const order = titles.map((node) => node.compareDocumentPosition(titles[titles.length - 1]) & Node.DOCUMENT_POSITION_FOLLOWING);
    expect(order.slice(0, -1).every(Boolean)).toBe(true);
    expect(screen.getByText("Partner accounts")).toBeTruthy();
    expect(screen.getByText("Not a fit")).toBeTruthy();
    expect(screen.getByText("People found")).toBeTruthy();
    expect(screen.getByText("Ada Rep")).toBeTruthy();
    expect(screen.getByText("Campaign funnel for 90 days")).toBeTruthy();
    expect(screen.getByText("Unassigned")).toBeTruthy();
    expect(screen.getByText("Stuck partner").getAttribute("href")).toBe("/deals/d9");
    expect(screen.getByText(/40 business days, limit 30/)).toBeTruthy();
    expect(screen.getByText(/median, 9 average \(2 moves\)/)).toBeTruthy();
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
