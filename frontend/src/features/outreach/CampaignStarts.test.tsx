import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { CampaignStart } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { CampaignStarts } from "./CampaignStarts";

vi.mock("@/shared/api/generated/outreach/outreach", () => ({ decideFinishedCampaign: vi.fn(), dismissOutreachCampaign: vi.fn(), startOutreachCampaign: vi.fn() }));

const start = (contacts: object[]): CampaignStart =>
  ({ task_id: "t1", company_id: "a1", company_name: "LabVantage", template: { id: "s1", name: "Beacon 19-day" }, templates: [{ id: "s1", name: "Beacon 19-day" }], contacts }) as unknown as CampaignStart;
const person = (fields: object) => ({ id: "p1", name: "Pat Lee", title: "VP", buying_role: "champion", ticked: false, ok: true, reason: null, note: null, ...fields });

function show(starts: CampaignStart[], waiting = 0) {
  return render(
    <MemoryRouter>
      <TooltipProvider>
        <CampaignStarts starts={starts} waiting={waiting} onChanged={vi.fn()} />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("Campaigns to start", () => {
  it("links every name to their page, and to their Activity tab where it says why they can't start", () => {
    show([start([person({ id: "p1", name: "Pat Lee", ok: false, reason: "Already in “Beacon 19-day”." }), person({ id: "p2", name: "Sam Roe" })])]);

    const card = screen.getByText("Start campaign for LabVantage").closest("li") as HTMLElement;
    expect(within(card).getByRole("link", { name: "Pat Lee" })).toHaveAttribute("href", "/prospects/p1?tab=activity");
    expect(within(card).getByRole("link", { name: "Sam Roe" })).toHaveAttribute("href", "/prospects/p2");
  });

  it("shows no card when there are none, only how many accounts wait on prospecting", () => {
    show([], 3);

    expect(screen.queryByText(/Campaigns to start/)).toBeNull();
    expect(screen.getByText(/3 more accounts are waiting on prospecting/)).toBeInTheDocument();
  });

  it("shows the waiting line under the cards that are there", () => {
    show([start([person({})])], 1);

    expect(screen.getByText(/Campaigns to start/)).toBeInTheDocument();
    expect(screen.getByText(/1 more account is waiting on prospecting/)).toBeInTheDocument();
  });
});
