import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { DealDetail, DealOptions } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { DealHeader } from "./DealHeader";

vi.mock("./ZippyMenu", () => ({ ZippyMenu: () => null }));

const options = {
  stages: [
    { id: "demo_scheduled", label: "Demo scheduled", color: "blue", group: "active" },
    { id: "demo_done", label: "Demo done", color: "blue", group: "active" },
    { id: "poc_wip", label: "POC WIP", color: "teal", group: "active" },
    { id: "closed_won", label: "Closed Won", color: "green", group: "closed" },
  ],
} as unknown as DealOptions;

function show(stage: string, fields: object = {}, canEdit = false, path = "/") {
  const deal = { id: "d1", name: "Acme – Beacon", stage, value: 25000, currency: "USD", forecast_category: "pipeline", account: null, owner: null, ...fields } as unknown as DealDetail;
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
      <TooltipProvider>
        <DealHeader deal={deal} options={options} canEdit={canEdit} isAdmin={false} back={{ to: "/deals", label: "Pipeline" }} save={vi.fn()} onMove={vi.fn()} onDelete={vi.fn()} onLogCall={vi.fn()} />
      </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("DealHeader", () => {
  it("leaves the Sales forecast and marketing-lead chips off a partner deal", () => {
    show("poc_wip", { is_marketing_lead: true }, false, "/partners/deals/d1");
    expect(screen.queryByText("Forecast: Pipeline")).toBeNull();
    expect(screen.queryByText("Marketing lead")).toBeNull();
  });

  it("keeps them on a Sales deal", () => {
    show("poc_wip", { is_marketing_lead: true });
    expect(screen.getByText("Forecast: Pipeline")).toBeInTheDocument();
    expect(screen.getByText("Marketing lead")).toBeInTheDocument();
  });

  it("shows the forecast while the deal is open", () => {
    show("poc_wip");
    expect(screen.getByText("Forecast: Pipeline")).toBeInTheDocument();
  });

  it("drops the forecast once the deal is closed", () => {
    show("closed_won");
    expect(screen.getByText("Closed Won")).toBeInTheDocument();
    expect(screen.queryByText(/Forecast:/)).not.toBeInTheDocument();
  });

  it("flags a name that shows no trace of the account, and lets someone say it's right", () => {
    show("poc_wip", { name_mismatch: true, account: { id: "a1", name: "Initech" } }, true);
    expect(screen.getByText("Name doesn't match Initech")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "This is right" })).toBeInTheDocument();
  });

  it("only offers that to someone who can edit", () => {
    show("poc_wip", { name_mismatch: true, account: { id: "a1", name: "Initech" } }, false);
    expect(screen.queryByRole("button", { name: "This is right" })).not.toBeInTheDocument();
  });

  it("says when a deal past its demo has no value, but not before or once it has one", () => {
    show("demo_done", { value: null });
    expect(screen.getByText("No value yet")).toBeInTheDocument();
  });

  it("doesn't ask before the demo", () => {
    show("demo_scheduled", { value: null });
    expect(screen.queryByText("No value yet")).not.toBeInTheDocument();
  });
});
