import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { NoNumber, ReEnrichOne } from "./NoNumber";

const api = vi.hoisted(() => ({ lookups: vi.fn(), enrich: vi.fn(), get: vi.fn(), update: vi.fn() }));
vi.mock("@/shared/api/generated/prospecting/prospecting", () => ({ phoneLookups: api.lookups, enrichProspects: api.enrich }));
vi.mock("@/shared/api/generated/prospects/prospects", () => ({ getProspect: api.get, updateProspect: api.update }));
const who = vi.hoisted(() => ({ canLookUp: true }));
vi.mock("@/shared/session/canLookUp", () => ({ useCanLookUp: () => who.canLookUp }));

const people = [
  { id: "p1", name: "Ria Shah" },
  { id: "p2", name: "Lena Hart" },
  { id: "p3", name: "Omar Ali" },
  { id: "p4", name: "Kai Lo" },
];

function show(onFound = vi.fn()) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <TooltipProvider>
          <NoNumber people={people} onFound={onFound} />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return onFound;
}

describe("calls with no number", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    who.canLookUp = true;
    api.lookups.mockResolvedValue([
      { prospect_id: "p1", state: "never" },
      { prospect_id: "p2", state: "not_found" },
      { prospect_id: "p3", state: "looking" },
      { prospect_id: "p4", state: "failed" },
    ]);
    api.enrich.mockResolvedValue({ queued: 2, skipped: 0, run_ids: [] });
  });

  it("says how many it skipped, and looks up nobody until an admin clicks", async () => {
    show();
    expect(await screen.findByText(/1 looking it up/)).toBeInTheDocument();
    expect(screen.getByText(/4 skipped: no phone number/)).toBeInTheDocument();
    expect(screen.getByText(/1 not found/)).toBeInTheDocument();
    expect(api.enrich).not.toHaveBeenCalled();
  });

  it("Re-enrich looks up only those never looked up or whose lookup didn't run, one credit each", async () => {
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Re-enrich 2 (2 credits)" }));
    await waitFor(() => expect(api.enrich).toHaveBeenCalledWith({ prospect_ids: ["p1", "p4"] }));
  });

  it("tells the page when someone's number came back, so they rejoin the queue", async () => {
    const onFound = show();
    await screen.findByText(/4 skipped/);
    api.lookups.mockResolvedValue([{ prospect_id: "p2", state: "not_found" }]);
    fireEvent.click(screen.getByRole("button", { name: "Re-enrich 2 (2 credits)" }));
    await waitFor(() => expect(onFound).toHaveBeenCalled());
    expect(await screen.findByText(/1 skipped/)).toBeInTheDocument();
  });

  it("shows a rep no Re-enrich, says an admin can look them up, and still lets them add a number", async () => {
    who.canLookUp = false;
    show();
    expect(await screen.findByText(/4 skipped: no phone number/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Re-enrich/ })).toBeNull();
    expect(screen.getByText("An admin can look them up.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Who" }));
    expect(screen.getAllByRole("button", { name: "Add number" })).toHaveLength(4);
    expect(api.enrich).not.toHaveBeenCalled();
  });

  it("on one call step, a rep sees No number on file and no button; an admin sees Re-enrich", () => {
    const one = () =>
      render(
        <QueryClientProvider client={new QueryClient()}>
          <TooltipProvider>
            <ReEnrichOne prospectId="p1" />
          </TooltipProvider>
        </QueryClientProvider>,
      );
    who.canLookUp = false;
    const rep = one();
    expect(screen.getByText("No number on file")).toBeInTheDocument();
    expect(screen.getByText("An admin can look it up.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Re-enrich/ })).toBeNull();
    rep.unmount();
    who.canLookUp = true;
    one();
    expect(screen.getByRole("button", { name: /Re-enrich/ })).toBeInTheDocument();
    expect(screen.queryByText("No number on file")).toBeNull();
  });

  it("lets the rep add a number by hand", async () => {
    api.get.mockResolvedValue({ version: 3 });
    api.update.mockResolvedValue({});
    const onFound = show();
    fireEvent.click(await screen.findByRole("button", { name: "Who" }));
    fireEvent.change(screen.getAllByLabelText("Phone number")[1], { target: { value: "+44 20 7946 0000" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Add number" })[1]);
    await waitFor(() => expect(api.update).toHaveBeenCalledWith("p2", { version: 3, phone: "+44 20 7946 0000" }));
    expect(onFound).toHaveBeenCalled();
  });

  it("shows nothing once everyone has a number", async () => {
    api.lookups.mockResolvedValue([]);
    show();
    await waitFor(() => expect(api.lookups).toHaveBeenCalled());
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.queryByText(/skipped/)).toBeNull();
  });
});
