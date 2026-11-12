import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { Scorecard } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { PlanRail } from "./PlanRail";

vi.mock("@/shared/api/legacyAnalytics", () => ({ callsToday: () => Promise.resolve({ total: 12, timezone: "UTC", cutoff: "" }) }));

const measure = (key: string, label: string, value: number, target: number | null, tracked = true) => ({ key, label, value, target, percent: 0, unit: "count", tracked });

const sdr = (over = {}) =>
  ({ sdr: { month_label: "November", points: 9, pending_points: 2, pending_meetings: 1, quota: 15, attainment: 60, band: "", expected_by_now: 11, activity: [measure("calls", "Calls", 100, 200)], gate_met: false, ...over } }) as unknown as Scorecard;

const ae = (over = {}) =>
  ({
    ae: {
      quarter_label: "Q4 2026",
      quarter_booked: 210000,
      quarter_quota: 350000,
      quarter_attainment: 60,
      next_gate: 70,
      gate_met: true,
      activity: [measure("a", "Qualified first meetings", 9, 16), measure("b", "CRM updated within 24h", 86, 100), measure("c", "ROI reviews", 2, 4), measure("d", "Not counted yet", 1, 1, false)],
      pipeline: [measure("p", "New qualified pipeline", 120, 400)],
      ...over,
    },
  }) as unknown as Scorecard;

const show = (card: Scorecard | undefined, isMe = true) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <TooltipProvider>
          <PlanRail card={card} isMe={isMe} />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );

describe("your plan", () => {
  it("shows an SDR's points, what's pending and how far behind pace", async () => {
    const { container } = show(sdr());
    expect(screen.getAllByText("Your plan").length).toBeGreaterThan(0);
    expect(screen.getByText("9 / 15")).toBeInTheDocument();
    expect(screen.getByText("1 meeting waiting on the AE's call (2 points)")).toBeInTheDocument();
    expect(screen.getByText("2 behind pace")).toBeInTheDocument();
    expect(screen.getByText("Activity gate: not yet")).toBeInTheDocument();
    expect(await screen.findByText("Calls today 12")).toBeInTheDocument();
    expect(container.textContent).not.toContain("$");
  });

  it("says when an SDR is on pace, and never in red", () => {
    show(sdr({ points: 12, pending_points: 0, pending_meetings: 0, gate_met: true }));
    expect(screen.getByText("On pace")).toBeInTheDocument();
    expect(screen.getByText("Activity gate met")).toBeInTheDocument();
    expect(screen.queryByText(/waiting on the AE/)).toBeNull();
    expect(document.querySelector(".text-danger")).toBeNull();
  });

  it("doesn't count calls for someone viewing a teammate's day", () => {
    show(sdr(), false);
    expect(screen.getAllByText("Their plan").length).toBeGreaterThan(0);
    expect(screen.queryByText(/Calls today/)).toBeNull();
  });

  it("shows an AE's quota, next gate and what they're measured on, with no call targets", () => {
    show(ae());
    expect(screen.getByText("Q4 2026 · first-year ACV")).toBeInTheDocument();
    expect(screen.getByText("$210,000")).toBeInTheDocument();
    expect(screen.getByText("Next gate 70%")).toBeInTheDocument();
    expect(screen.getByText("Qualified first meetings")).toBeInTheDocument();
    expect(screen.getByText("New qualified pipeline")).toBeInTheDocument();
    expect(screen.queryByText("Not counted yet")).toBeNull();
    expect(screen.queryByText(/Calls/)).toBeNull();
  });

  it("is hidden for someone with no plan card", () => {
    const { container } = show({} as Scorecard);
    expect(container).toBeEmptyDOMElement();
    expect(show(undefined).container).toBeEmptyDOMElement();
  });

  it("links to the Sales plan", () => {
    show(ae());
    expect(screen.getByRole("link", { name: "Sales plan →" })).toHaveAttribute("href", "/plan");
  });
});
