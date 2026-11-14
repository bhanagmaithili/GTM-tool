import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ListProspectsParams } from "@/shared/api/generated/model";
import { downloadCsv } from "@/shared/lib/csv";
import { toast, TooltipProvider } from "@/shared/ui";
import { ProspectsPage } from "./ProspectsPage";

const TOTAL = 120;
const listed = vi.fn();
const session = vi.hoisted(() => ({ role: "admin", grouped: false, group: null as string | null }));

vi.mock("@/shared/api/generated/prospects/prospects", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api/generated/prospects/prospects")>()),
  useListProspects: (params: ListProspectsParams) => {
    listed(params);
    return { isLoading: false, error: null, isPlaceholderData: false, data: { items: [], total: TOTAL, limit: params.limit, offset: params.offset } };
  },
  useGetProspectSummary: () => ({ data: undefined }),
  useGetProspectOptions: () => ({ data: undefined }),
  listProspects: vi.fn().mockResolvedValue({ items: [], total: 0, limit: 200, offset: 0 }),
}));
// The export was refused (no "Export lists"): downloadCsv has said so and saved nothing.
vi.mock("@/shared/lib/csv", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/shared/lib/csv")>()), downloadCsv: vi.fn().mockResolvedValue(false) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
vi.mock("@/shared/session/me", () => ({ useCan: () => false, useMe: () => ({ data: { id: "u1", name: "Ada", role: session.role, is_admin: true, capabilities: [], flags: [] } }) }));
vi.mock("@/shared/session/preferences", () => ({ usePreference: <T,>(key: string, fallback: T) => [key === "prospects.group_by_account" ? session.grouped : key === "prospects.group" ? session.group : fallback, () => undefined, true] }));

vi.mock("@/features/accounts/AccountsPage", () => ({
  AccountsPage: ({ inProspects }: { inProspects?: { title: string; groupSwitch: React.ReactNode } }) => (
    <div>
      <h1>{inProspects?.title}</h1>
      {inProspects?.groupSwitch}
    </div>
  ),
}));

function open(at: string) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter initialEntries={[at]}>
          <ProspectsPage />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("ProspectsPage", () => {
  afterEach(() => {
    session.role = "admin";
    session.grouped = false;
    session.group = null;
  });

  it("shows the Accounts list, under the Prospects title and with the Group switch, when Group is Accounts", () => {
    session.group = "accounts";
    listed.mockClear();
    open("/prospects");
    expect(screen.getByRole("heading", { name: "Prospects" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Accounts" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "By account" })).toBeInTheDocument();
    expect(listed).not.toHaveBeenCalled();
  });

  it.each(["ceo", "sales_head", "admin", "ae", "sdr", "marketing"])("offers By account to a %s", (role) => {
    session.role = role;
    open("/prospects");

    expect(screen.getByRole("radio", { name: "By account" })).toBeInTheDocument();
  });

  it("reads grouped people in account order, whatever sort the view starts on", async () => {
    session.grouped = true;
    open("/prospects?sort=touched");

    await waitFor(() => expect(listed).toHaveBeenLastCalledWith(expect.objectContaining({ sort: "company_asc" })));
  });

  it("a page past the end (its rows were just deleted, or an old link) goes back to the last page", async () => {
    open("/prospects?page=5");

    // 120 prospects at 50 a page: the last page starts at 100, not an empty one at 250.
    await waitFor(() => expect(listed).toHaveBeenLastCalledWith(expect.objectContaining({ offset: 100 })));
    expect(screen.getByText(/101–120 of 120/)).toBeInTheDocument();
  });

  it("doesn't say the export worked when it was refused", async () => {
    const success = vi.spyOn(toast, "success");
    open("/prospects");

    await userEvent.click(screen.getByRole("button", { name: /Export/ }));

    await waitFor(() => expect(downloadCsv).toHaveBeenCalled());
    expect(success).not.toHaveBeenCalled();
  });
});
