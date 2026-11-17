import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { referenceMarketing, type PoolEntry, type ReferenceRequestRow } from "@/features/advocacy/referenceApi";
import ReferencePoolPage from "./ReferencePoolPage";

vi.mock("@/shared/api/generated/advocacy/advocacy", () => ({ useListCustomerAccounts: () => ({ data: [{ id: "c9", name: "New Customer" }] }) }));

const entry: PoolEntry = { id: "p1", account: { id: "c1", name: "Acme" }, status: "in_pool", contact_name: null, contact_title: null, industry: "Fintech", region: "EU", use_cases: ["go-live"], notes: null, times_used: 2, calls_given: 1, last_used_on: "2026-11-01", usable: true, why_not: null };
const request: ReferenceRequestRow = {
  id: "r1", status: "proposed", need: "A bank that moved off spreadsheets", industry: "Fintech", region: null, use_case: null, for_account: { id: "x", name: "Prospect Co" }, requested_by: { id: "u", name: "Mina" }, chosen: null,
  decision_note: null, decided_at: null, call_given_on: null, can_decide: false, created_at: "2026-11-17T00:00:00", agent_message: "Ranked here", owner: null, can_choose: true, can_mark_call: false,
  candidates: [{ pool_id: "p1", account: { id: "c1", name: "Acme" }, score: 1, why: "Same industry", owner: { id: "o", name: "Olu" }, times_used: 2, last_used_on: null }],
};

function open() {
  vi.spyOn(referenceMarketing, "tally").mockResolvedValue({ pool: 1, usable: 1, requests_open: 1, calls_given: 1 });
  vi.spyOn(referenceMarketing, "pool").mockResolvedValue([entry]);
  vi.spyOn(referenceMarketing, "requests").mockResolvedValue([request]);
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ReferencePoolPage />
    </QueryClientProvider>,
  );
}

afterEach(() => vi.restoreAllMocks());

describe("ReferencePoolPage", () => {
  it("shows the pool with its tags, usage and whether the customer can be offered", async () => {
    open();
    expect(await screen.findByText("Fintech · EU · go-live")).toBeTruthy();
    expect(screen.getByText("Can be offered")).toBeTruthy();
    expect(screen.getByText("Calls given", { selector: "div" })).toBeTruthy();
  });

  it("submits a request and lists a candidate to choose", async () => {
    const create = vi.spyOn(referenceMarketing, "create").mockResolvedValue({ ...request, log: [] });
    const choose = vi.spyOn(referenceMarketing, "choose").mockResolvedValue({ ...request, log: [], status: "waiting_owner" });
    open();
    fireEvent.change(await screen.findByPlaceholderText(/A bank that moved off spreadsheets in under a quarter/), { target: { value: "Reference for a lender" } });
    fireEvent.click(screen.getByRole("button", { name: "Request reference" }));
    await waitFor(() => expect(create).toHaveBeenCalledWith(expect.objectContaining({ need: "Reference for a lender" })));
    fireEvent.click(await screen.findByRole("button", { name: "Choose" }));
    await waitFor(() => expect(choose).toHaveBeenCalledWith("r1", "p1"));
  });

  it("saves edited tags as a clean list", async () => {
    const change = vi.spyOn(referenceMarketing, "changeEntry").mockResolvedValue(entry);
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Edit tags" }));
    fireEvent.change(screen.getByLabelText("Use cases"), { target: { value: "go-live, migration, go-live" } });
    fireEvent.click(screen.getByRole("button", { name: "Save tags" }));
    await waitFor(() => expect(change).toHaveBeenCalledWith("p1", expect.objectContaining({ use_cases: ["go-live", "migration"] })));
  });
});
