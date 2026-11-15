import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import OwnershipHealthPage from "./OwnershipHealthPage";

const row = (over: object) => ({ account_id: "a", account_name: "Acme", side: "sales", issue: "no_sdr", issue_label: "No SDR", link: "/accounts/a", suggested_fix: "", info: false, ...over });
const data = vi.hoisted(() => ({ value: undefined as unknown }));
vi.mock("@/shared/api/generated/ownership-health/ownership-health", () => ({ useGetOwnershipHealth: () => ({ data: data.value, isLoading: false, error: null }) }));

function open() {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <OwnershipHealthPage />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("OwnershipHealthPage", () => {
  it("lists what needs an owner, filters by side, and says whether the morning message is on", () => {
    data.value = {
      rows: [row({}), row({ account_id: "b", account_name: "Moved", side: "partner", issue: "no_owner", issue_label: "No owner at all", link: "/partners/accounts/b" })],
      counts: { accounts: 2, deals: 0, by_issue: { no_sdr: 1, no_owner: 1 } },
      deals_without_account: 3,
      switch_on: false,
    };
    open();
    expect(screen.getByText(/2 accounts need an owner/)).toBeTruthy();
    expect(screen.getByText(/are off\./)).toBeTruthy();
    expect(screen.getByText("Acme")).toBeTruthy();
    expect(screen.getByText("Moved")).toBeTruthy();
    expect(screen.getByText(/3 open deals have no account/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Side"), { target: { value: "partner" } });
    expect(screen.queryByText("Acme")).toBeNull();
    expect(screen.getByText("Moved")).toBeTruthy();
  });

  it("says so when nothing needs an owner", () => {
    data.value = { rows: [], counts: { accounts: 0, deals: 0, by_issue: {} }, deals_without_account: 0, switch_on: true };
    open();
    expect(screen.getByText("Nothing needs an owner")).toBeTruthy();
  });
});
