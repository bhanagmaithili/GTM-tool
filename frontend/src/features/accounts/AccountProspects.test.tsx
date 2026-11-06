import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { AccountProspects } from "./AccountProspects";

const list = vi.fn();
let total = 3;
let timelineData: { summary: Record<string, unknown>; rows: unknown[] } | undefined;
vi.mock("@/shared/api/generated/prospects/prospects", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api/generated/prospects/prospects")>()),
  useGetProspectOptions: () => ({ data: undefined }),
  useListProspects: (params: unknown) => {
    list(params);
    return { data: { items: [], total, limit: 25, offset: 0 }, isLoading: false };
  },
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
vi.mock("@/shared/api/generated/timeline/timeline", () => ({ useGetCampaignTimeline: () => ({ data: timelineData }) }));
let viewer: { id: string; view_only?: boolean } | undefined;
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: viewer }) }));
vi.mock("@/features/prospects/AddProspectDialog", () => ({
  AddProspectDialog: ({ account, onClose }: { account?: { id: string; name: string }; onClose: () => void }) => (
    <div role="dialog" aria-label="Add a prospect">
      {account?.name}
      <button onClick={onClose}>Close</button>
    </div>
  ),
}));
vi.mock("@/features/prospects/ProspectBulkBar", () => ({ ProspectBulkBar: () => null }));
vi.mock("@/features/prospects/prospectColumns", () => ({ prospectColumns: () => [] }));

const show = () =>
  render(
    <MemoryRouter>
      <TooltipProvider>
        <AccountProspects account={{ id: "a1", name: "Acme" }} onSequence={vi.fn()} />
      </TooltipProvider>
    </MemoryRouter>,
  );
const type = (value: string) => fireEvent.change(screen.getByRole("searchbox", { name: "Search people" }), { target: { value } });

describe("AccountProspects", () => {
  beforeEach(() => {
    list.mockClear();
    total = 3;
    timelineData = undefined;
    viewer = undefined;
  });

  it("says how the account has gone, above the people", () => {
    timelineData = { summary: { people: 6, reached: 6, positive: 2, negative: 1, no_reply: 3, positive_touches: [3, 4] }, rows: [] };
    show();

    expect(screen.getByText("6 people, 6 reached, 2 positive (touches 3 and 4), 1 not interested, 3 no reply yet")).toBeInTheDocument();
    expect(screen.getByText("Meeting booked")).toBeInTheDocument();
  });

  it("leaves that line out until someone's been reached", () => {
    timelineData = { summary: { people: 2, reached: 0, positive: 0, negative: 0, no_reply: 0, positive_touches: [] }, rows: [] };
    show();

    expect(screen.queryByText(/reached/)).not.toBeInTheDocument();
  });

  it("searches this account's people, however it's worded", async () => {
    show();
    type("vp services");

    await waitFor(() => expect(list).toHaveBeenLastCalledWith({ account_id: "a1", q: "vp services", limit: 25, offset: 0 }));
    expect(await screen.findByText("3 people match")).toBeInTheDocument();
  });

  it("hides Add everyone while searching, since it always means everyone", async () => {
    show();
    expect(screen.getByRole("button", { name: /Add everyone to a sequence/ })).toBeInTheDocument();
    type("vp");

    await waitFor(() => expect(screen.queryByRole("button", { name: /Add everyone to a sequence/ })).not.toBeInTheDocument());
  });

  it("says when nobody matches, and clears the search", async () => {
    show();
    total = 0;
    type("nobody");

    expect(await screen.findByText("Nobody here matches")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Clear search" }));
    await waitFor(() => expect(list).toHaveBeenLastCalledWith({ account_id: "a1", limit: 25, offset: 0 }));
  });

  it("has no search bar when there's nobody to search", () => {
    total = 0;
    show();

    expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
    expect(screen.getByText("No prospects at this account yet")).toBeInTheDocument();
  });

  it("adds a prospect here, with this account already chosen", () => {
    viewer = { id: "u1" };
    show();
    fireEvent.click(screen.getByRole("button", { name: /Add prospect/ }));

    expect(screen.getByRole("dialog", { name: "Add a prospect" })).toHaveTextContent("Acme");
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("offers no Add prospect to someone who can only look", () => {
    viewer = { id: "u1", view_only: true };
    show();

    expect(screen.queryByRole("button", { name: /Add prospect/ })).not.toBeInTheDocument();
  });
});
