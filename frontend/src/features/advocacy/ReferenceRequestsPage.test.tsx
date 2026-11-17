import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import ReferenceRequestsPage from "./ReferenceRequestsPage";
import { referenceRequests } from "./referenceApi";

const base = { industry: "Fintech", region: null, use_case: null, for_account: { id: "p", name: "Prospect Co" }, requested_by: { id: "u", name: "Mina" }, chosen: { account: { id: "c", name: "Acme" } }, decision_note: null, decided_at: null, call_given_on: null, can_decide: true, created_at: "2026-11-17T00:00:00" };

function open() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ReferenceRequestsPage />
    </QueryClientProvider>,
  );
}

describe("ReferenceRequestsPage", () => {
  it("shows what waits for me with approve and decline, and my history below", async () => {
    vi.spyOn(referenceRequests, "mine").mockResolvedValue([
      { ...base, id: "1", status: "waiting_owner", need: "A bank that moved off spreadsheets" },
      { ...base, id: "2", status: "approved", need: "x", chosen: { account: { id: "d", name: "Done Ltd" } }, decided_at: "2026-11-10T00:00:00" },
    ]);
    const approve = vi.spyOn(referenceRequests, "approve").mockResolvedValue({ ...base, id: "1", status: "approved", need: "" });
    open();
    expect(await screen.findByText("A bank that moved off spreadsheets")).toBeTruthy();
    expect(screen.getByText(/Nothing is sent to Acme until you approve/)).toBeTruthy();
    expect(screen.getByText("Done Ltd")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(approve).toHaveBeenCalledWith("1"));
  });

  it("sends the reason when I decline", async () => {
    vi.spyOn(referenceRequests, "mine").mockResolvedValue([{ ...base, id: "3", status: "waiting_owner", need: "n" }]);
    const decline = vi.spyOn(referenceRequests, "decline").mockResolvedValue({ ...base, id: "3", status: "declined", need: "" });
    open();
    fireEvent.change(await screen.findByLabelText(/Why you would decline Acme/), { target: { value: "In renewal talks" } });
    fireEvent.click(screen.getByRole("button", { name: "Decline" }));
    await waitFor(() => expect(decline).toHaveBeenCalledWith("3", "In renewal talks"));
  });
});
