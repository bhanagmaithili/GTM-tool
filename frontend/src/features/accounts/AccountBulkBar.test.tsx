import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ExportAccountsParams } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { AccountBulkBar } from "./AccountBulkBar";

const api = vi.hoisted(() => ({ people: vi.fn() }));
vi.mock("@/shared/api/generated/accounts/accounts", async (load) => ({ ...(await load<object>()), getCampaignPeople: api.people }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "u1", role: "ae", is_admin: false, capabilities: [] } }) }));
vi.mock("./useRefreshAccounts", () => ({ useRefreshAccounts: () => vi.fn() }));
vi.mock("@/features/accounts/AccountsEnrollDialog", () => ({ AccountsEnrollDialog: ({ accountIds, onlyFree }: { accountIds: string[]; onlyFree: boolean }) => <p>enrolling {accountIds.join("+")} free:{String(onlyFree)}</p> }));

const selection = (ids: string[]) =>
  ({ count: ids.length, isAll: false, tableSelection: { selected: new Set(ids), onChange: vi.fn() }, resolve: async () => ids.map((id) => ({ id })), clear: vi.fn() }) as never;

function show(ids: string[], params: Partial<ExportAccountsParams> = {}) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <AccountBulkBar selection={selection(ids)} options={undefined} team={[]} canAssign={false} exportParams={params as ExportAccountsParams} />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("accounts bulk bar", () => {
  beforeEach(() => api.people.mockReset());

  it("offers Add to sequence and starts from 'only people not in a sequence' when that filter is on", async () => {
    api.people.mockResolvedValue({ running: 2, prospect_ids: [], people: 0, accounts: 2, accounts_without_people: 0 });
    show(["a1", "a2"], { outreach: "people_free" });
    fireEvent.click(screen.getByRole("button", { name: /Add to sequence/ }));
    expect(await screen.findByText("enrolling a1+a2 free:true")).toBeInTheDocument();
  });

  it("hides Pause campaigns when nothing is running in the selection", async () => {
    api.people.mockResolvedValue({ running: 0, prospect_ids: [], people: 3, accounts: 1, accounts_without_people: 0 });
    show(["a1"]);
    await waitFor(() => expect(screen.queryByRole("button", { name: /Pause campaigns/ })).toBeNull());
    expect(screen.getByRole("button", { name: /Add to sequence/ })).toBeInTheDocument();
  });

  it("keeps Pause campaigns when something is running", async () => {
    api.people.mockResolvedValue({ running: 4, prospect_ids: [], people: 3, accounts: 1, accounts_without_people: 0 });
    show(["a1"]);
    await waitFor(() => expect(api.people).toHaveBeenCalled());
    expect(screen.getByRole("button", { name: /Pause campaigns/ })).toBeInTheDocument();
  });
});
