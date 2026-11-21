import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { CampaignCard } from "./CampaignCard";

describe("the campaigns strip on Activity", () => {
  it("shows what waits on people and links to the Campaigns tab, with no campaigns table or Instantly panel", () => {
    render(
      <MemoryRouter>
        <TooltipProvider>
          <CampaignCard campaign={{ by_rep: [{ id: "u1", name: "Ada Lovelace", waiting: 12 }], inboxes: 4, manual_linkedin: 7 }} />
        </TooltipProvider>
      </MemoryRouter>,
    );
    expect(screen.getByText(/12 drafts waiting for approval/)).toBeInTheDocument();
    expect(screen.getByText(/4 sending inboxes/)).toBeInTheDocument();
    expect(screen.getByText(/7 LinkedIn steps by hand/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /See the campaigns/ }).getAttribute("href")).toBe("/sales-analytics/campaigns");
    expect(screen.queryByText("Older Instantly campaigns")).toBeNull();
    expect(screen.queryByRole("table")).toBeNull();
  });
});
