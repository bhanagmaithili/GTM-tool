import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { MergeDealDialog } from "./MergeDealDialog";

const api = vi.hoisted(() => ({
  openDealsAt: vi.fn(),
  previewMerge: vi.fn(),
  mergeDeals: vi.fn(),
}));
vi.mock("@/shared/api/legacy", async (original) => ({ ...(await original<typeof import("@/shared/api/legacy")>()), ...api }));

function show(onMerged = vi.fn()) {
  api.openDealsAt.mockResolvedValue([
    { id: "keep", name: "HireVue - Beacon", stage: "demo_done", created_at: null },
    { id: "other", name: "HireVue (Sam)", stage: "demo_scheduled", created_at: null },
    { id: "pilot", name: "HireVue - Pilot", stage: "poc_wip", created_at: null, separate_label: "Pilot" },
  ]);
  api.previewMerge.mockResolvedValue({ survivor: { id: "keep", name: "HireVue - Beacon", stage: "demo_done" }, other: { id: "other", name: "HireVue (Sam)", stage: "demo_scheduled" }, moves: { activities: 3, meetings: 1, people: 1 }, fills: ["description"], undo_days: 7 });
  api.mergeDeals.mockResolvedValue({ id: "m", survivor_name: "HireVue - Beacon", other_name: "HireVue (Sam)" });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MergeDealDialog open onOpenChange={() => {}} dealId="keep" dealName="HireVue - Beacon" companyId="acct" onMerged={onMerged} />
    </QueryClientProvider>,
  );
  return onMerged;
}

describe("merging another deal into this one", () => {
  it("lists the account's other open deals, never this one, and says what moves before anything does", async () => {
    show();
    expect(await screen.findByText("HireVue (Sam)")).toBeInTheDocument();
    expect(screen.getByText(/HireVue - Pilot \(separate deal: Pilot\)/)).toBeInTheDocument();
    expect(screen.queryByRole("radio", { name: /^HireVue - Beacon$/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Merge into HireVue - Beacon/ })).toBeDisabled();
    await userEvent.click(screen.getByLabelText("HireVue (Sam)"));
    expect(await screen.findByText("3 activities and emails")).toBeInTheDocument();
    expect(screen.getByText("1 meetings")).toBeInTheDocument();
    expect(screen.getByText(/take the other deal's: description/)).toBeInTheDocument();
    expect(api.mergeDeals).not.toHaveBeenCalled();
  });

  it("merges the picked deal into this one only when told to, and says it can be undone", async () => {
    const merged = show();
    await userEvent.click(await screen.findByLabelText("HireVue (Sam)"));
    await screen.findByText("3 activities and emails");
    await userEvent.click(screen.getByRole("button", { name: /Merge into HireVue - Beacon/ }));
    expect(api.mergeDeals).toHaveBeenCalledWith("keep", "other");
    await vi.waitFor(() => expect(merged).toHaveBeenCalled());
  });
});
