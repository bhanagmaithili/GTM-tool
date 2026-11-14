import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { PipelineSummary } from "@/features/deals/PipelineSummary";
import { TooltipProvider } from "@/shared/ui";
import { PARTNER_COUNT, PARTNER_SUMMARY_HINTS } from "./partnerHowWeCount";
import { PartnerCloseDate } from "./PartnerCloseDate";

const data = vi.hoisted(() => ({
  period: "month", offset: 0, label: "November 2026", start: "2026-11-01", end: "2026-11-30",
  total: { key: "total", label: "All", deals: 1, value: 50000 },
  by_stage: [
    { key: "p_pilot_live", label: "PILOT LIVE", color: "#06b6d4", deals: 1, value: 50000 },
    { key: "p_agreement", label: "PARTNER AGREEMENT", color: "#f59e0b", deals: 0, value: 0 },
  ],
  by_owner: [{ key: "u1", label: "Pia Partner", color: null, deals: 1, value: 50000, stages: [{ key: "p_pilot_live", label: "PILOT LIVE", color: "#06b6d4", deals: 1, value: 50000 }] }],
  deals: [{ id: "d1", name: "Devsinc - Partnership", owner_id: "u1", owner: "Pia Partner", stage: "p_pilot_live", stage_label: "PILOT LIVE", value: 50000, close_date: "2026-11-20" }],
  overdue: [], undated: 2,
}));
vi.mock("@/shared/api/generated/analytics/analytics", () => ({ useGetAnalyticsPartnerCloseDate: () => ({ data, isLoading: false, error: null, refetch: vi.fn() }) }));

describe("Partnerships pipeline by close date", () => {
  it("lists the partner stages and deals with partner links, and counts deals with no date", () => {
    render(<MemoryRouter><TooltipProvider><PartnerCloseDate /></TooltipProvider></MemoryRouter>);
    expect(screen.getByText("Pipeline by close date")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Devsinc - Partnership" }).getAttribute("href")).toBe("/partners/deals/d1");
    expect(screen.getByText("No close date")).toBeTruthy();
    expect(screen.getByText("2")).toBeTruthy();
    expect(screen.getByText("Deals closing: November 2026")).toBeTruthy();
  });
});

describe("pipeline summary hover texts", () => {
  const summary = { buckets: [{ key: "tofu", count: 3, weighted: [] }], engagement: [], needs_attention: 0, stalled: 0, overdue_close: 0, missing_close: 0, committed: 0 };
  const state = { engagement: [], needs_attention: false, stalled: false, close_passed: false, close: [], committed: false };
  const view = (workspace: "sales" | "partner") =>
    render(<TooltipProvider><PipelineSummary workspace={workspace} summary={summary as never} visibleCards={undefined} state={state as never} update={vi.fn()} /></TooltipProvider>);

  it("has its own text for each partner figure, and none that names a Sales stage", () => {
    expect(PARTNER_SUMMARY_HINTS.tofu).toBe(PARTNER_COUNT.pipelineTofu);
    for (const text of Object.values(PARTNER_SUMMARY_HINTS)) expect(text).not.toMatch(/Marketing Lead|Reprospect|MEDDPICC|Qualified|PoC/i);
  });

  it("still renders for Sales and for Partnerships", () => {
    expect(view("sales").getByText("ToFU")).toBeTruthy();
    view("partner");
    expect(screen.getAllByText("ToFU").length).toBe(2);
  });
});

describe("the hover on a pipeline summary card", () => {
  const summary = { buckets: [{ key: "tofu", count: 3, weighted: [] }], engagement: [], needs_attention: 0, stalled: 0, overdue_close: 0, missing_close: 0, committed: 0 };
  const state = { engagement: [], needs_attention: false, stalled: false, close_passed: false, close: [], committed: false };
  const hover = async (workspace: "sales" | "partner") => {
    const { unmount } = render(<TooltipProvider><PipelineSummary workspace={workspace} summary={summary as never} visibleCards={undefined} state={state as never} update={vi.fn()} /></TooltipProvider>);
    await userEvent.hover(screen.getByText("ToFU"));
    const found = (await screen.findAllByText(/./, { selector: "[role=tooltip]" })).map((node) => node.textContent).join(" ");
    unmount();
    return found;
  };

  it("keeps Sales's text for Sales and uses the partner text in Partnerships", async () => {
    expect(await hover("sales")).toContain("Top of the funnel");
    expect(await hover("partner")).toContain("Partner fit confirmed");
  });
});
