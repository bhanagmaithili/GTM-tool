import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { ExpansionPage } from "./ExpansionPage";

const api = vi.hoisted(() => ({ plays: vi.fn(), milestones: vi.fn(), play: vi.fn(), accept: vi.fn(), decline: vi.fn(), sync: vi.fn(), flip: vi.fn(), create: vi.fn(), me: vi.fn() }));
vi.mock("@/shared/api/generated/expansion/expansion", () => ({
  useListExpansionPlays: () => ({ data: api.plays(), isLoading: false, error: null }),
  useListExpansionMilestones: () => ({ data: api.milestones() }),
  useGetExpansionPlay: () => ({ data: api.play(), isLoading: false, error: null }),
  useAcceptExpansionPlay: () => ({ mutateAsync: api.accept, isPending: false }),
  useDeclineExpansionPlay: () => ({ mutateAsync: api.decline, isPending: false }),
  useSyncExpansionCustomers: () => ({ mutateAsync: api.sync, isPending: false }),
  useGetExpansionSettings: () => ({ data: { auto_sync: false } }),
  useChangeExpansionSettings: () => ({ mutateAsync: api.flip, isPending: false }),
  useCreateExpansionMilestone: () => ({ mutateAsync: api.create, isPending: false }),
  useListExpansionCustomers: () => ({ data: [{ id: "a1", name: "Encore Co" }] }),
  getListExpansionPlaysQueryKey: () => ["plays"],
  getListExpansionMilestonesQueryKey: () => ["milestones"],
  getGetExpansionPlayQueryKey: (id: string) => ["play", id],
  getGetExpansionSettingsQueryKey: () => ["expansion-settings"],
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: api.me() }) }));

const milestone = { id: "m1", account: { id: "a1", name: "Encore Co" }, kind: "go_live", title: "Encore went live", happened_on: "2026-11-10", due_on: null, notes: null, source: "closed_won", play_id: "p1", created_by: null, created_at: "2026-11-10T00:00:00" };
const play = (over = {}) => ({ id: "p1", account: { id: "a1", name: "Encore Co" }, milestone, title: "Expand Encore Co after go-live", status: "proposed", task_id: "t1", decided_by: null, decided_on: null, decision_note: null, created_at: "2026-11-10T00:00:00", ...over });

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <ExpansionPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Expansion", () => {
  beforeEach(() => {
    api.plays.mockReset().mockReturnValue([play()]);
    api.milestones.mockReset().mockReturnValue([milestone]);
    api.play.mockReset().mockReturnValue({ ...play(), events: [{ id: "e1", kind: "created", by: null, body: "raised by the go-live", created_at: "2026-11-10T00:00:00" }] });
    api.accept.mockReset().mockResolvedValue({});
    api.decline.mockReset().mockResolvedValue({});
    api.sync.mockReset().mockResolvedValue({ customers_seen: 3, milestones_added: 2, plays_added: 2 });
    api.flip.mockReset().mockResolvedValue({});
    api.me.mockReset().mockReturnValue({ is_admin: false, view_only: false });
  });

  it("lists the play cards and the milestones, marking the one a Closed Won deal raised", () => {
    show();
    expect(screen.getByText("Expand Encore Co after go-live", { exact: false })).toBeInTheDocument();
    expect(screen.getByText("From a Closed Won deal")).toBeInTheDocument();
    expect(screen.getByText("Milestones on customers")).toBeInTheDocument();
  });

  it("accepts a play card with an optional note", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: /Encore Co/ }));
    await userEvent.type(screen.getByLabelText("Note (needed to decline)"), "Good fit");
    await userEvent.click(screen.getByRole("button", { name: "Accept" }));
    expect(api.accept).toHaveBeenCalledWith({ playId: "p1", data: { note: "Good fit" } });
  });

  it("won't decline without a reason, and declines with one", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: /Encore Co/ }));
    await userEvent.click(screen.getByRole("button", { name: "Decline" }));
    expect(screen.getByText("Say why you are declining it.")).toBeInTheDocument();
    expect(api.decline).not.toHaveBeenCalled();
    await userEvent.type(screen.getByLabelText("Note (needed to decline)"), "Not now");
    await userEvent.click(screen.getByRole("button", { name: "Decline" }));
    expect(api.decline).toHaveBeenCalledWith({ playId: "p1", data: { note: "Not now" } });
  });

  it("checks for new customers, and shows the daily-look switch to an admin only", async () => {
    show();
    expect(screen.queryByLabelText(/Look at Closed Won deals every day/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Check for new customers" }));
    expect(api.sync).toHaveBeenCalled();
  });

  it("lets an admin turn the daily look on", async () => {
    api.me.mockReturnValue({ is_admin: true, view_only: false });
    show();
    await userEvent.click(screen.getByLabelText(/Look at Closed Won deals every day/));
    expect(api.flip).toHaveBeenCalledWith({ data: { auto_sync: true } });
  });
});
