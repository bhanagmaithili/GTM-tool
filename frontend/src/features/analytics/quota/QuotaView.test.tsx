import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { AeQuota } from "./AeQuota";
import { SdrQuota } from "./SdrQuota";

vi.mock("@/shared/api/generated/plan/plan", async (original) => ({ ...(await original<object>()), useMarkRoiReview: () => ({ mutate: vi.fn(), isPending: false }) }));

const measure = (key: string, value: number, target: number | null, tracked = true) => ({ key, label: key, value, target, percent: target ? (100 * value) / target : null, unit: "count" as const, tracked });
const wrap = (node: React.ReactNode) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter>{node}</MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );

describe("the quota view", () => {
  it("shows an SDR's quarter against three months of quota, without a pace line", () => {
    wrap(
      <SdrQuota
        userId="u1"
        bands={[20, 70, 100]}
        gateLine={80}
        card={{ period: "quarter", window_start: "2026-11-01", window_end: "2026-11-30", month_label: "November 2026", points: 9, pending_points: 3, quarter_pending_points: 7, pending_meetings: 1, quarter_pending_meetings: 2, quota: 15, attainment: 60, band: null, expected_by_now: 8, quarter_label: "Q3 FY26", quarter_points: 24, quarter_quota: 45, quarter_attainment: 53.3, activity: [measure("dials", 470, 2400)], gate_met: false, ramp: false, meetings: [] }}
      />,
    );
    expect(screen.getByText("24 of 45")).toBeInTheDocument();
    // The quarter's own waiting meetings (2), not the month's (1), and the link lists the quarter.
    expect(screen.getByRole("link", { name: "2" }).getAttribute("href")).toBe("/meetings?view=past&scope=team&plan=pending&plan_user=u1&plan_period=quarter");
    expect(screen.getByText(/Closures: points · Q3 FY26/)).toBeInTheDocument();
    expect(screen.queryByText("On pace for today")).not.toBeInTheDocument();
    // The badge names the row holding it back: dials 470 of 2,400 is 20%.
    expect(screen.getByText("Below the 80% gate: dials 20%")).toBeInTheDocument();
  });

  it("puts the dates on the rows that come from the Activity tab's pass", () => {
    wrap(
      <SdrQuota
        userId="u1"
        bands={[20, 70, 100]}
        gateLine={80}
        card={{ period: "month", window_start: "2026-11-01", window_end: "2026-11-30", month_label: "November 2026", points: 9, pending_points: 3, quarter_pending_points: 7, pending_meetings: 1, quarter_pending_meetings: 2, quota: 15, attainment: 60, band: null, expected_by_now: 8, quarter_label: "Q3 FY26", quarter_points: 24, quarter_quota: 45, quarter_attainment: 53.3, activity: [measure("dials", 470, 2400), measure("emails", 488, null)], gate_met: false, ramp: false, meetings: [] }}
      />,
    );
    expect(screen.getAllByText(/Counted 1 Nov – \d+ Nov\. The Activity tab counts the period it is set to/).length).toBeGreaterThan(0);
  });

  it("gives a past quarter its own range, never 'to date'", () => {
    wrap(
      <SdrQuota
        userId="u1"
        bands={[20, 70, 100]}
        gateLine={80}
        card={{ period: "quarter", window_start: "2026-07-01", window_end: "2026-09-30", month_label: "November 2026", points: 9, pending_points: 3, quarter_pending_points: 7, pending_meetings: 1, quarter_pending_meetings: 2, quota: 15, attainment: 60, band: null, expected_by_now: 8, quarter_label: "Q3 FY26", quarter_points: 24, quarter_quota: 45, quarter_attainment: 53.3, activity: [measure("dials", 470, 2400), measure("emails", 488, null)], gate_met: false, ramp: false, meetings: [] }}
      />,
    );
    expect(screen.getAllByText(/Counted 1 Jul – 30 Sep\./).length).toBeGreaterThan(0);
    expect(screen.queryByText(/to date/)).not.toBeInTheDocument();
  });

  it("tells an AE which won deals carry no amount and what next quarter needs", () => {
    wrap(
      <AeQuota
        userId="u1"
        gateLine={80}
        card={{
          period: "quarter", window_start: "2026-11-01", window_end: "2026-11-30", quarter_label: "Q3 FY26", year_label: "FY26", month_label: "November 2026", quarter_booked: 0, quarter_quota: 250000, quarter_attainment: 0, year_booked: 0, year_quota: 1160000, year_attainment: 0, gate: null, next_gate: 40,
          activity: [measure("roi_reviews", 0, 9, false)], pipeline: [], gate_met: false, ramp: null, won: [], quarter_won: [], won_without_amount: 2, next_quarter_label: "Q4 FY26", next_quarter_quota: 280000, pipeline_needed: 840000, open_pipeline: 610000, still_to_close: 250000, pipeline_buckets: [], held: [], waiting: [],
        }}
      />,
    );
    expect(screen.getByText(/won this quarter have no amount/)).toBeInTheDocument();
    expect(screen.getByText("Qualified pipeline by close date")).toBeInTheDocument();
    expect(screen.getByText("Not recorded yet")).toBeInTheDocument();
  });

  it("opens each figure's list with the period and person in the link, and leaves a zero as plain text", () => {
    wrap(
      <SdrQuota
        userId="u1"
        bands={[20, 70, 100]}
        gateLine={80}
        card={{ period: "month", window_start: "2026-11-01", window_end: "2026-11-30", month_label: "November 2026", points: 9, pending_points: 0, quarter_pending_points: 0, pending_meetings: 0, quarter_pending_meetings: 0, quota: 15, attainment: 60, band: null, expected_by_now: 8, quarter_label: "Q3 FY26", quarter_points: 24, quarter_quota: 45, quarter_attainment: 53.3, activity: [measure("touches", 1010, 1200), measure("dials", 0, 800), measure("qualified_meetings", 6, 10)], gate_met: false, ramp: false, meetings: [] }}
      />,
    );
    const href = (name: RegExp) => screen.getByRole("link", { name }).getAttribute("href");
    expect(href(/9 of 15/)).toBe("/meetings?view=past&scope=team&plan=counted&plan_user=u1&plan_period=month");
    expect(href(/24 of 45/)).toBe("/meetings?view=past&scope=team&plan=counted&plan_user=u1&plan_period=quarter");
    expect(href(/^1,010$/)).toBe("/sales-analytics/quota?list=touches&person=u1&period=month");
    expect(href(/^6$/)).toBe("/meetings?view=past&scope=team&plan=counted&plan_user=u1&plan_period=month");
    expect(screen.queryByRole("link", { name: /^0$/ })).not.toBeInTheDocument(); // zero dials, and zero pending points
  });

  it("links an AE's closures, pipeline and activity to their deals and meetings", () => {
    wrap(
      <AeQuota
        userId="a1"
        gateLine={80}
        card={{
          period: "quarter", window_start: "2026-11-01", window_end: "2026-11-30", quarter_label: "Q3 FY26", year_label: "FY26", month_label: "November 2026", quarter_booked: 90000, quarter_quota: 250000, quarter_attainment: 36, year_booked: 0, year_quota: 1160000, year_attainment: 0, gate: null, next_gate: 40,
          activity: [measure("qualified_first_meetings", 2, 48), measure("roi_reviews", 0, 9)], pipeline: [{ ...measure("new_qualified", 60000, 1200000), unit: "usd" as const }], gate_met: false, ramp: null, won: [], quarter_won: [], won_without_amount: 1,
          next_quarter_label: "Q4 FY26", next_quarter_quota: 280000, pipeline_needed: 840000, open_pipeline: 260000, still_to_close: 160000, pipeline_buckets: [{ key: "this" as const, label: "Closing Q3 FY26", amount: 100000, deals: 2 }, { key: "next" as const, label: "Closing Q4 FY26", amount: 260000, deals: 3 }, { key: "unscheduled" as const, label: "No close date", amount: 0, deals: 0 }], held: [], waiting: [],
        }}
      />,
    );
    const href = (name: RegExp) => screen.getByRole("link", { name }).getAttribute("href");
    expect(href(/\$90,000/)).toBe("/deals?mine=0&view=table&plan=won&plan_user=a1&plan_period=quarter");
    expect(href(/1 deal/)).toBe("/deals?mine=0&view=table&plan=won_no_amount&plan_user=a1&plan_period=quarter");
    expect(href(/\$100,000 · 2 deals/)).toBe("/deals?mine=0&view=table&plan=pipeline_this&plan_user=a1&plan_period=quarter");
    expect(href(/\$260,000 · 3 deals/)).toBe("/deals?mine=0&view=table&plan=pipeline_next&plan_user=a1&plan_period=quarter");
    expect(screen.getByText(/against \$160,000 still to close/)).toBeInTheDocument();
    expect(href(/\$60,000/)).toBe("/deals?mine=0&view=table&plan=new_qualified&plan_user=a1&plan_period=quarter");
    expect(href(/^2$/)).toBe("/meetings?view=past&scope=team&plan=qualified&plan_user=a1&plan_period=quarter");
  });
});
