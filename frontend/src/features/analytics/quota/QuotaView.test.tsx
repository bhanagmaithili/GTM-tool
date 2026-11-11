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
        bands={[20, 70, 100]}
        gateLine={80}
        card={{ period: "quarter", month_label: "November 2026", points: 9, pending_points: 3, quota: 15, attainment: 60, band: null, expected_by_now: 8, quarter_label: "Q3 FY26", quarter_points: 24, quarter_quota: 45, quarter_attainment: 53.3, activity: [measure("dials", 470, 2400)], gate_met: false, ramp: false, meetings: [] }}
      />,
    );
    expect(screen.getByText("24 of 45")).toBeInTheDocument();
    expect(screen.getByText(/Closures: points · Q3 FY26/)).toBeInTheDocument();
    expect(screen.queryByText("On pace for today")).not.toBeInTheDocument();
    expect(screen.getByText("Below the 80% gate")).toBeInTheDocument();
  });

  it("tells an AE which won deals carry no amount and what next quarter needs", () => {
    wrap(
      <AeQuota
        gateLine={80}
        card={{
          period: "quarter", quarter_label: "Q3 FY26", year_label: "FY26", month_label: "November 2026", quarter_booked: 0, quarter_quota: 250000, quarter_attainment: 0, year_booked: 0, year_quota: 1160000, year_attainment: 0, gate: null, next_gate: 40,
          activity: [measure("roi_reviews", 0, 9, false)], pipeline: [], gate_met: false, ramp: null, won: [], quarter_won: [], won_without_amount: 2, next_quarter_label: "Q4 FY26", next_quarter_quota: 280000, pipeline_needed: 840000, open_pipeline: 610000, held: [], waiting: [],
        }}
      />,
    );
    expect(screen.getByText(/2 deals won this quarter have no amount/)).toBeInTheDocument();
    expect(screen.getByText("Pipeline for Q4 FY26")).toBeInTheDocument();
    expect(screen.getByText("Not measured yet")).toBeInTheDocument();
  });
});
