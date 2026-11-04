import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { DealDetail, MeddpiccDimension } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { DealMeddpicc } from "./DealMeddpicc";

vi.mock("./MeddpiccStagePanel", () => ({ MeddpiccStagePanel: () => null }));
vi.mock("./readiness", async (actual) => ({ ...(await actual<typeof import("./readiness")>()), useReadiness: () => ({ data: undefined, reading: false, readAgain: vi.fn() }) }));

function show(pain: Partial<MeddpiccDimension>, save = vi.fn(() => Promise.resolve())) {
  const dimension = { key: "identify_pain", label: "Identify pain", level: 0, flag: "red", scored: true, notes: null, summary: null, contact_name: null, ai_reason: null, ai_confidence: null, updated_at: null, ...pain };
  const meddpicc = { score: null, green: 0, yellow: 0, red: 1, forecast_category: "pipeline", blockers: [], yellows: [], dimensions: [dimension] };
  render(
    <TooltipProvider>
      <DealMeddpicc deal={{ id: "d1", meddpicc } as unknown as DealDetail} options={undefined} canEdit save={save} />
    </TooltipProvider>,
  );
  return save;
}

describe("DealMeddpicc level prompt", () => {
  it("asks for a level when an item has notes but none, and sets Identified in one click", () => {
    const save = show({ summary: "Onboarding takes 90 days and two hires a year." });
    expect(screen.getByText(/has notes but no level yet/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Set to Identified" }));
    expect(save).toHaveBeenCalledWith({ qualification: { meddpicc: { identify_pain: 1 }, meddpicc_reviewed_at: expect.any(String) } });
  });

  it("says nothing when there's a level, or nothing written", () => {
    show({ notes: "They want faster go-lives.", level: 1 });
    expect(screen.queryByText(/has notes but no level yet/i)).not.toBeInTheDocument();
  });
});
