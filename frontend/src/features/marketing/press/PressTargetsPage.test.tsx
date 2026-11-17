import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { PressTargetsPage } from "./PressTargetsPage";

const api = vi.hoisted(() => ({ list: vi.fn(), archive: vi.fn(), restore: vi.fn(), create: vi.fn(), change: vi.fn(), history: vi.fn() }));
vi.mock("@/shared/api/generated/press-targets/press-targets", () => ({
  useListPressTargets: (params: unknown) => ({ data: api.list(params), isLoading: false, error: null }),
  useArchivePressTarget: () => ({ mutateAsync: api.archive, isPending: false }),
  useRestorePressTarget: () => ({ mutateAsync: api.restore, isPending: false }),
  useCreatePressTarget: () => ({ mutateAsync: api.create, isPending: false }),
  useChangePressTarget: () => ({ mutateAsync: api.change, isPending: false }),
  useListPitchPieces: () => ({ data: [{ id: "p1", title: "Analyst briefing pitch", status: "draft" }] }),
  usePressTargetHistory: () => ({ data: api.history(), isLoading: false, error: null }),
  getListPressTargetsQueryKey: () => ["press-targets"],
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Harika" }, { id: "u2", name: "Avinash" }] }) }));
vi.mock("./mentionsApi", () => ({
  useMonthlyMentions: () => ({ isLoading: false, isError: true }),
  useSaveMentions: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useLinkMention: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useTargetMentions: () => ({ data: [] }),
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "u1" } }) }));

const target = (over = {}) => ({
  id: "t1", name: "Dana Lee", outlet: "Gartner", kind: "analyst", status: "pitched", owner: { id: "u1", name: "Harika" }, last_contact_on: "2026-11-10",
  last_contact_set_by: { id: "u2", name: "Avinash" }, last_contact_set_at: "2026-11-10T09:00:00", notes: "Covers implementation tooling.", pitch_piece: null, archived: false,
  created_at: "2026-11-01T09:00:00", updated_at: "2026-11-10T09:00:00", ...over,
});

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <PressTargetsPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Press targets", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.list.mockReturnValue([target()]);
    api.history.mockReturnValue([{ id: "e1", kind: "status", by: { id: "u1", name: "Harika" }, body: "Status: To pitch → Pitched", created_at: "2026-11-10T09:00:00" }]);
  });

  it("shows each target with its status, owner and last contact with who set it", () => {
    show();
    expect(screen.getByText("Dana Lee")).toBeInTheDocument();
    expect(screen.getByText("at Gartner")).toBeInTheDocument();
    // "Pitched" is also an option in the status filter, so look inside the target's own row.
    const row = screen.getByText("Dana Lee").closest("li") as HTMLElement;
    expect(within(row).getByText("Pitched")).toBeInTheDocument();
    expect(screen.getByText(/Harika owns it/)).toBeInTheDocument();
    expect(screen.getByText(/set by Avinash/)).toBeInTheDocument();
  });

  it("sends the chosen filters and the search to the list", async () => {
    show();
    await userEvent.selectOptions(screen.getByLabelText("Status"), "covered");
    await userEvent.selectOptions(screen.getByLabelText("Owner"), "u2");
    await userEvent.type(screen.getByLabelText("Search targets"), "gartner");
    const last = api.list.mock.calls[api.list.mock.calls.length - 1]?.[0];
    expect(last).toMatchObject({ status: "covered", owner_id: "u2", q: "gartner" });
  });

  it("archives a target and shows its history", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: "Archive" }));
    expect(api.archive).toHaveBeenCalledWith({ targetId: "t1" });
    await userEvent.click(screen.getByRole("button", { name: "History" }));
    expect(screen.getByText("Status: To pitch → Pitched")).toBeInTheDocument();
  });

  it("offers Restore, not Change, on an archived target", () => {
    api.list.mockReturnValue([target({ archived: true })]);
    show();
    expect(screen.getByRole("button", { name: "Restore" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Change" })).toBeNull();
  });

  it("needs a name and an outlet before it adds a target", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: /Add a target/ }));
    await userEvent.click(screen.getByRole("button", { name: "Add the target" }));
    expect(screen.getByText("Say who it is")).toBeInTheDocument();
    expect(api.create).not.toHaveBeenCalled();
    await userEvent.type(screen.getByPlaceholderText("Dana Lee"), "Sam Ortiz");
    await userEvent.type(screen.getByPlaceholderText("Gartner"), "TechCrunch");
    await userEvent.click(screen.getByRole("button", { name: "Add the target" }));
    expect(api.create).toHaveBeenCalledWith({ data: expect.objectContaining({ name: "Sam Ortiz", outlet: "TechCrunch", owner_id: "u1", status: "to_pitch" }) });
  });
});
