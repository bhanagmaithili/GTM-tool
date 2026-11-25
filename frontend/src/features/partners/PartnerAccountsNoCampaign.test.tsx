import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import PartnerAccountsPage from "./PartnerAccountsPage";

const list = vi.hoisted(() => vi.fn());

vi.mock("@/shared/api/generated/partner-accounts/partner-accounts", () => ({
  useListPartnerAccounts: (params: unknown) => {
    list(params);
    return { data: { items: [], total: 0 }, isLoading: false, error: null, refetch: vi.fn() };
  },
  usePartnerTeam: () => ({ data: [] }),
  usePartnerSearchTerms: () => ({ data: undefined }),
}));
vi.mock("@/features/tags/TagFilter", () => ({ TagFilter: () => null }));
vi.mock("./usePartnerTags", async (load) => ({
  ...(await load<object>()),
  usePartnerTags: () => ({ partner_type: [], platforms: [], tier: [], motion: [], source: [] }),
}));
vi.mock("./PartnerBulkBar", () => ({ PartnerBulkBar: () => null }));
vi.mock("./PartnerAccountsActions", () => ({ PartnerAccountsActions: () => null }));
vi.mock("@/shared/session/me", async (load) => ({ ...(await load<object>()), useCan: () => false }));

const open = (url: string) =>
  render(
    <MemoryRouter initialEntries={[url]}>
      <TooltipProvider>
        <PartnerAccountsPage />
      </TooltipProvider>
    </MemoryRouter>,
  );
const lastParams = () => list.mock.calls[list.mock.calls.length - 1][0] as Record<string, unknown>;

describe("Partnerships accounts opened from My day's no-campaign card", () => {
  beforeEach(() => list.mockClear());

  it("asks for the caller's accounts with no campaign and says so, with a way back", () => {
    open("/partners/accounts?no_campaign=1&mine=1");
    expect(lastParams()).toMatchObject({ no_campaign: true, mine: true });
    expect(screen.getByText(/Showing your accounts with no campaign yet/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show all" }));
    expect(lastParams().no_campaign).toBeUndefined();
    expect(lastParams().mine).toBeUndefined();
    expect(screen.queryByText(/Showing your accounts with no campaign yet/)).toBeNull();
  });

  it("without the link's params it asks for nothing extra and shows no line", () => {
    open("/partners/accounts");
    expect(lastParams().no_campaign).toBeUndefined();
    expect(screen.queryByText(/with no campaign yet/)).toBeNull();
  });
});
