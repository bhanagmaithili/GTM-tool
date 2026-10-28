import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { DealDetail, DealOptions } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { DealHeader } from "./DealHeader";

const options = {
  stages: [
    { id: "poc_wip", label: "POC WIP", color: "teal", group: "active" },
    { id: "closed_won", label: "Closed Won", color: "green", group: "closed" },
  ],
} as unknown as DealOptions;

function show(stage: string) {
  const deal = { id: "d1", name: "Acme – Beacon", stage, value: 25000, currency: "USD", forecast_category: "pipeline", account: null, owner: null } as unknown as DealDetail;
  render(
    <MemoryRouter>
      <TooltipProvider>
        <DealHeader deal={deal} options={options} canEdit={false} isAdmin={false} back={{ to: "/deals", label: "Pipeline" }} save={vi.fn()} onMove={vi.fn()} onDelete={vi.fn()} onLogCall={vi.fn()} />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("DealHeader", () => {
  it("shows the forecast while the deal is open", () => {
    show("poc_wip");
    expect(screen.getByText("Forecast: Pipeline")).toBeInTheDocument();
  });

  it("drops the forecast once the deal is closed", () => {
    show("closed_won");
    expect(screen.getByText("Closed Won")).toBeInTheDocument();
    expect(screen.queryByText(/Forecast:/)).not.toBeInTheDocument();
  });
});
