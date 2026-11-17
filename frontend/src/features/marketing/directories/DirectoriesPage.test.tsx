import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { DirectoriesPage } from "./DirectoriesPage";

const api = vi.hoisted(() => ({ list: vi.fn(), referrals: vi.fn(), posted: vi.fn(), piece: vi.fn(), archive: vi.fn(), create: vi.fn(), change: vi.fn() }));
vi.mock("@/shared/api/generated/directories/directories", () => ({
  useListDirectoryListings: () => ({ data: api.list(), isLoading: false, error: null }),
  useGetDirectoryReferrals: () => ({ data: api.referrals() }),
  useGetDirectoryListing: () => ({ data: { events: [{ id: "e1", kind: "created", by: { id: "u1", name: "Vinay" }, body: "Added G2.", created_at: "2026-11-10T09:00:00" }] }, isLoading: false }),
  useMarkDirectoryListingPosted: () => ({ mutateAsync: api.posted, isPending: false }),
  useMakeDirectoryListingPiece: () => ({ mutateAsync: api.piece, isPending: false }),
  useArchiveDirectoryListing: () => ({ mutateAsync: api.archive, isPending: false }),
  useCreateDirectoryListing: () => ({ mutateAsync: api.create, isPending: false }),
  useChangeDirectoryListing: () => ({ mutateAsync: api.change, isPending: false }),
  getListDirectoryListingsQueryKey: () => ["directories"],
  getGetDirectoryReferralsQueryKey: () => ["directory-referrals"],
  getGetDirectoryListingQueryKey: (id: string) => ["directory", id],
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Vinay" }] }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "u1" } }) }));

const row = (over = {}) => ({
  id: "d1", name: "G2", listing_url: "https://g2.com/products/beacon", destination_url: "https://beacon.li/demo", tracked_link: "https://beacon.li/demo?utm_source=directory&utm_medium=listing&utm_content=directory-g2",
  utm_source: "directory", utm_medium: "listing", utm_campaign: "partner-directories", utm_content: "directory-g2", side: "marketing", owner: { id: "u1", name: "Vinay" }, status: "drafting", notes: null, asset_id: "a1",
  piece: { id: "p1", status: "in_review", step: "Step 1 of 2: Vinay", waiting_on: { id: "u1", name: "Vinay" }, posted_at: null }, posted_at: null, last_check_at: null, last_check_ok: null, check_failed_at: null,
  last_check_note: null, archived: false, created_at: "2026-11-10T09:00:00", updated_at: "2026-11-10T09:00:00", ...over,
});

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <DirectoriesPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Partner directories", () => {
  beforeEach(() => {
    api.list.mockReset().mockReturnValue([
      row(),
      row({ id: "d2", name: "Capterra", status: "posted", piece: null, tracked_link: null, last_check_at: "2026-11-16T09:00:00", last_check_ok: false, check_failed_at: "2026-11-16T09:00:00", posted_at: "2026-11-01T09:00:00" }),
    ]);
    api.referrals.mockReset().mockReturnValue({ since: "2026-10-17", until: "2026-11-16", total_leads: 4, total_sessions: 120, other_leads: 0, items: [{ listing_id: "d1", name: "G2", status: "drafting", utm_content: "directory-g2", leads: 4, sessions: 120 }] });
    api.posted.mockReset().mockResolvedValue({});
    api.piece.mockReset().mockResolvedValue({});
    api.archive.mockReset().mockResolvedValue({});
    api.create.mockReset().mockResolvedValue({});
    api.change.mockReset().mockResolvedValue({});
  });

  it("shows the tracked link, the listing text's approval step, referrals, and that a failed check leaves a listing Posted", () => {
    show();
    expect(screen.getByText("https://beacon.li/demo?utm_source=directory&utm_medium=listing&utm_content=directory-g2")).toBeInTheDocument();
    expect(screen.getByText(/In review, Step 1 of 2: Vinay \(waiting on Vinay\)/)).toBeInTheDocument();
    expect(screen.getByText(/4 leads, 120 sessions/)).toBeInTheDocument();
    expect(screen.getByText(/check failed \(it stays Posted\)/)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Mark as posted" })).toHaveLength(1); // a posted listing has no button
  });

  it("will not mark a listing posted without a web address, then sends it", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: "Mark as posted" }));
    const field = screen.getByLabelText("Where the listing is live");
    await userEvent.clear(field);
    await userEvent.click(screen.getAllByRole("button", { name: "Mark as posted" }).slice(-1)[0]);
    expect(screen.getByText("Paste the address the listing is live at")).toBeInTheDocument();
    expect(api.posted).not.toHaveBeenCalled();
    await userEvent.type(field, "https://g2.com/products/beacon/live");
    await userEvent.click(screen.getAllByRole("button", { name: "Mark as posted" }).slice(-1)[0]);
    expect(api.posted).toHaveBeenCalledWith({ listingId: "d1", data: { url: "https://g2.com/products/beacon/live" } });
  });

  it("adds a directory only with a name, and makes the listing text for a row without one", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: /Add a directory/ }));
    await userEvent.click(screen.getByRole("button", { name: "Add the directory" }));
    expect(screen.getByText("Give the directory a name")).toBeInTheDocument();
    expect(api.create).not.toHaveBeenCalled();
    await userEvent.type(screen.getByLabelText("Directory name"), "AppExchange");
    await userEvent.click(screen.getByRole("button", { name: "Add the directory" }));
    expect(api.create).toHaveBeenCalledWith({ data: expect.objectContaining({ name: "AppExchange", side: "marketing", owner_id: "u1" }) });
    await userEvent.click(screen.getByRole("button", { name: "Make the listing text" }));
    expect(api.piece).toHaveBeenCalledWith({ listingId: "d2" });
  });
});
