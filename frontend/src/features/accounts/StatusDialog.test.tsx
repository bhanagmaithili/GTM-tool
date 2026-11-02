import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { StatusDialog } from "./StatusDialog";

const { setStatus, setLater } = vi.hoisted(() => ({ setStatus: vi.fn(() => Promise.resolve({})), setLater: vi.fn(() => Promise.resolve({})) }));
vi.mock("@/shared/api/legacy", () => ({ setAccountStatus: setStatus }));
vi.mock("@/shared/api/generated/accounts/accounts", () => ({
  getGetAccountQueryKey: () => ["account"],
  getGetAccountHistoryQueryKey: () => ["history"],
  getGetAccountReviewLaterQueryKey: () => ["later"],
  getGetAccountSummaryQueryKey: () => ["summary"],
  getListAccountsQueryKey: () => ["list"],
  setAccountReviewLater: setLater,
}));

const statuses = [
  { value: "customer", label: "Customer" },
  { value: "in_pipeline", label: "In Pipeline" },
  { value: "cold", label: "Cold" },
  { value: "reach_out_later", label: "Reach Out Later" },
];

const show = (status: string | null) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <StatusDialog account={{ id: "a1", account_status: status } as never} options={{ statuses } as never} open onOpenChange={vi.fn()} />
      </TooltipProvider>
    </QueryClientProvider>,
  );

describe("StatusDialog", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-11-01T12:00:00") });
    setStatus.mockClear();
    setLater.mockClear();
  });
  afterEach(() => vi.useRealTimers());

  it("offers only what a person decides, and says what the CRM worked out", () => {
    show("in_pipeline");

    expect(screen.getAllByRole("option").map((option) => option.textContent)).toEqual(["Work it out automatically", "Cold", "Reach Out Later"]);
    expect(screen.getByText(/It reads In Pipeline now/)).toBeInTheDocument();
  });

  it("asks when to come back to a Reach Out Later account", async () => {
    show("in_pipeline");

    await userEvent.selectOptions(screen.getByRole("combobox"), "reach_out_later");
    expect(screen.getByLabelText("Review on")).toHaveValue("2027-02-01");
    await userEvent.click(screen.getByRole("button", { name: "6 months" }));
    await userEvent.type(screen.getByRole("textbox", { name: /Reason/ }), "Budget freeze until May");
    await userEvent.click(screen.getByRole("button", { name: "Save status" }));

    await waitFor(() => expect(setLater).toHaveBeenCalledWith("a1", { on: "2027-05-01", note: "Budget freeze until May" }));
    expect(setStatus).toHaveBeenCalledWith("a1", "reach_out_later", "Budget freeze until May");
  });

  it("hands a decision back to the CRM", async () => {
    show("cold");

    await userEvent.selectOptions(screen.getByRole("combobox"), "");
    await userEvent.click(screen.getByRole("button", { name: "Save status" }));

    await waitFor(() => expect(setStatus).toHaveBeenCalledWith("a1", null, null));
    expect(setLater).not.toHaveBeenCalled();
  });
});
