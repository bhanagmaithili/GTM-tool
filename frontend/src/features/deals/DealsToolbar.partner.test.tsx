import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { DealsToolbar } from "./DealsToolbar";
import { noFilters, type DealListState } from "./useDealListState";

vi.mock("@/features/partners/usePartnerTags", async (original) => ({
  ...(await original<typeof import("@/features/partners/usePartnerTags")>()),
  usePartnerTags: () => ({ partner_type: [{ value: "si", label: "SI" }], platforms: [], tier: [], motion: [], source: [] }),
}));
vi.mock("./DealViews", () => ({ DealViews: () => null }));

const state = { ...noFilters(), view: "board", q: "", mine: false, close_month: "", sort: "stage" } as DealListState;

function toolbarAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <TooltipProvider>
        <DealsToolbar state={state} update={vi.fn()} reset={vi.fn()} hasFilters={false} options={undefined} team={[]} onOpenSearch={vi.fn()} />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("DealsToolbar partner filters", () => {
  it("offers the partner's tags on the Partnerships pipeline only", () => {
    const partner = toolbarAt("/partners/deals");
    expect(screen.getByText("Partner type")).toBeInTheDocument();
    partner.unmount();
    toolbarAt("/deals");
    expect(screen.queryByText("Partner type")).toBeNull();
  });
});
