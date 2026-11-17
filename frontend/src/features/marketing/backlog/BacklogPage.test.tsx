import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { BacklogPage } from "./BacklogPage";

vi.mock("./IdeaTabs", () => ({ IdeaTabs: ({ channel, canAct }: { channel: { id: string }; canAct: boolean }) => <div data-testid="ideas" data-channel={channel.id} data-can-act={String(canAct)} /> }));

const api = vi.hoisted(() => ({ channels: vi.fn(), items: vi.fn(), one: vi.fn(), accept: vi.fn(), reject: vi.fn(), add: vi.fn(), ready: vi.fn(), readyError: vi.fn(), ask: vi.fn(), me: vi.fn(), step: vi.fn(), approve: vi.fn() }));
vi.mock("./backlogApi", () => ({
  useBacklogChannels: () => ({ data: api.channels(), isLoading: false, error: null }),
  useBacklogItems: (channelId: string | null, status: string | null) => ({ data: api.items(channelId, status), isLoading: false, error: null }),
  useBacklogItem: () => ({ data: api.one(), isLoading: false, error: null }),
  useAcceptBacklogItem: () => ({ mutateAsync: api.accept, isPending: false }),
  useRejectBacklogItem: () => ({ mutateAsync: api.reject, isPending: false }),
  useReopenBacklogItem: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useChangeBacklogItem: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useAddBacklogItem: () => ({ mutateAsync: api.add, isPending: false }),
  useSuggestStatus: () => ({ data: api.ready(), error: api.readyError() }),
  useAskForSuggestions: () => ({ mutateAsync: api.ask, isPending: false }),
  useAcceptStep: () => ({ data: api.step() }),
  useSaveAcceptStep: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useApproveBacklogItem: () => ({ mutateAsync: api.approve, isPending: false }),
  useDeclineBacklogItem: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: api.me() }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u9", name: "Raghav" }] }) }));

const counters = { suggested: 1, accepted: 2, scheduled: 0, done: 0, rejected: 1, ever_accepted: 2, ever_rejected: 1, accept_rate: 0.667 };
const channel = (over = {}) => ({ id: "c1", name: "Pillar pages (5)", motion_name: "Be found", owner: { id: "u1", name: "Harika" }, owner_note: null, can_manage: true, counters, ...over });
function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <BacklogPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}
const railButton = (name: RegExp) => screen.getAllByRole("button", { name }).find((b) => b.closest("nav"))!;

describe("Backlog page", () => {
  beforeEach(() => {
    window.history.pushState({}, "", "/");
    api.channels.mockReset().mockReturnValue([
      channel(),
      channel({ id: "c2", name: "Blog articles", can_manage: false, owner: { id: "u2", name: "Anita" }, counters: { ...counters, suggested: 4, accepted: 0 } }),
      channel({ id: "c3", name: "Webinars", motion_name: "Be known", can_manage: false, owner: null, owner_note: "Events lead" }),
      channel({ id: "c4", name: "Old podcast", parked: true, motion_name: "Be known" }),
    ]);
    api.me.mockReset().mockReturnValue({ id: "u1", is_admin: false, role: "marketing" });
    api.ready.mockReset().mockReturnValue({ ready: false, message: "Suggestions from the Marketing agent aren't switched on yet." });
    api.readyError.mockReset().mockReturnValue(null);
    api.ask.mockReset().mockResolvedValue({ queued: true, message: "Asked the Marketing agent." });
    api.items.mockReset().mockReturnValue([]);
    api.add.mockReset();
  });

  it("opens an owner on My channels, grouped by motion, with the two counts and parked channels hidden", () => {
    show();
    expect(screen.getByRole("heading", { name: "Be found" })).toBeInTheDocument();
    expect(railButton(/Pillar pages/)).toBeInTheDocument();
    expect(screen.queryByText(/Blog articles/)).toBeNull(); // not hers
    expect(screen.queryByText(/Old podcast/)).toBeNull(); // parked
    expect(screen.getByLabelText("1 to review")).toBeInTheDocument();
    expect(screen.getByLabelText("2 up next")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Pillar pages (5)" })).toBeInTheDocument();
  });

  it("opens a head or an admin on All, other owners' channels read-only", async () => {
    api.me.mockReturnValue({ id: "u9", is_admin: false, role: "marketing_head" });
    show();
    expect(railButton(/Blog articles/)).toBeInTheDocument();
    await userEvent.click(railButton(/Blog articles/));
    expect(screen.getByTestId("ideas")).toHaveAttribute("data-can-act", "false");
    expect(screen.getByText(/You can read this backlog; its owner decides/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Add my own/ })).toBeDisabled();
  });

  it("switches between My channels and All, searches, and can show parked channels", async () => {
    show();
    await userEvent.click(screen.getByRole("radio", { name: "All" }));
    expect(railButton(/Blog articles/)).toBeInTheDocument();
    await userEvent.type(screen.getByRole("searchbox", { name: "Search channels" }), "web");
    expect(screen.queryByText(/Blog articles/)).toBeNull();
    expect(railButton(/Webinars/)).toBeInTheDocument();
    await userEvent.clear(screen.getByRole("searchbox", { name: "Search channels" }));
    expect(screen.queryByText(/Old podcast/)).toBeNull();
    await userEvent.click(screen.getByLabelText(/Show parked channels/));
    expect(railButton(/Old podcast/)).toBeInTheDocument();
  });

  it("says who owns the channel and what the next run needs, from the API when it sends it and from the counts when not", () => {
    api.channels.mockReturnValue([channel({ cadence: "Weekly", next_run: { sequence_name: "Pillar run", needs_theme_by: "2026-12-04T00:00:00" } })]);
    show();
    expect(screen.getByText(/Owner: Harika · Weekly/)).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent(/Pillar run needs a theme by .* The top idea in Up next becomes the theme/);
    api.channels.mockReturnValue([channel({ counters: { ...counters, accepted: 0 } })]);
    show();
    expect(screen.getAllByRole("note").some((n) => /Nothing is in Up next yet/.test(n.textContent ?? ""))).toBe(true);
  });

  it("has ONE Get ideas box: with a theme it asks for ideas on it, without one for the channel, and not before the agent is on", async () => {
    show();
    expect(screen.getByRole("button", { name: /Get ideas/ })).toBeDisabled();
    cleanup();
    api.ready.mockReturnValue({ ready: true, message: null });
    show();
    await userEvent.click(screen.getByRole("button", { name: /Get ideas/ }));
    expect(api.ask).toHaveBeenLastCalledWith("c1");
    await userEvent.type(screen.getByLabelText(/Theme \(optional\)/), "  Why PS margins shrink ");
    await userEvent.click(screen.getByRole("button", { name: /Get ideas/ }));
    expect(api.ask).toHaveBeenLastCalledWith({ channelId: "c1", theme: "Why PS margins shrink" });
    expect(screen.queryByText(/Suggest for my theme/)).toBeNull();
  });

  it("shows the box on every channel, switched off for someone who doesn't own it", async () => {
    api.ready.mockReturnValue({ ready: true, message: null });
    api.me.mockReturnValue({ id: "u9", is_admin: false, role: "marketing_head" });
    show();
    await userEvent.click(railButton(/Blog articles/));
    expect(screen.getByLabelText(/Theme \(optional\)/)).toBeDisabled();
    expect(screen.getByRole("button", { name: /Get ideas/ })).toBeDisabled();
  });

  it("shows a running agent, and the 'already working' answer, as a banner and not an error", async () => {
    api.ready.mockReturnValue({ ready: true, message: null });
    api.channels.mockReturnValue([channel({ running: true })]);
    show();
    expect(screen.getByRole("status")).toHaveTextContent(/already working on ideas/);
    expect(screen.getByRole("button", { name: /Get ideas/ })).toBeDisabled();
    cleanup();
    api.channels.mockReturnValue([channel()]);
    api.ask.mockRejectedValue(new Error("The agent is already working on this channel"));
    show();
    await userEvent.click(screen.getByRole("button", { name: /Get ideas/ }));
    expect(await screen.findByRole("status")).toHaveTextContent(/already working on this channel/);
  });

  it("opens on the channel a link names, by name, even when it is not one of hers", () => {
    window.history.pushState({}, "", "/marketing/backlog?channel=Blog%20articles");
    show();
    expect(screen.getByTestId("ideas")).toHaveAttribute("data-channel", "c2");
  });

  it("can switch channel", async () => {
    show();
    await userEvent.click(screen.getByRole("radio", { name: "All" }));
    await userEvent.click(railButton(/Webinars/));
    expect(screen.getByTestId("ideas")).toHaveAttribute("data-channel", "c3");
    expect(screen.getByText(/Events lead/)).toBeInTheDocument();
  });

  it("folds the channel list behind the picked channel on a phone", () => {
    show();
    expect(screen.getByRole("button", { name: /Channel: Pillar pages/ })).toHaveAttribute("aria-expanded", "false");
  });

  it("never leaves Get ideas silently grey: it says Checking, why the agent isn't ready, who decides, or what failed", async () => {
    api.ready.mockReturnValue(undefined);
    show();
    expect(screen.getByText("Checking…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Get ideas/ })).toBeDisabled();
    cleanup();
    api.ready.mockReturnValue({ ready: false, message: "The agent slot is switched off." });
    show();
    expect(screen.getByText("The agent slot is switched off.")).toBeInTheDocument();
    cleanup();
    api.ready.mockReturnValue(undefined);
    api.readyError.mockReturnValue(new Error("502 Bad Gateway"));
    show();
    expect(screen.getByText(/Couldn't check whether the Marketing agent is ready: 502 Bad Gateway/)).toBeInTheDocument();
    cleanup();
    api.readyError.mockReturnValue(null);
    api.ready.mockReturnValue({ ready: true, message: null });
    api.me.mockReturnValue({ id: "u9", is_admin: false, role: "marketing_head" });
    show();
    await userEvent.click(railButton(/Blog articles/));
    expect(screen.getByText("You can read this backlog; its owner decides.")).toBeInTheDocument();
  });

  it("shows the error text next to Get ideas when the request fails", async () => {
    api.ready.mockReturnValue({ ready: true, message: null });
    api.ask.mockRejectedValue(new Error("The Marketing agent timed out"));
    show();
    await userEvent.click(screen.getByRole("button", { name: /Get ideas/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The Marketing agent timed out");
  });

  it("says so when a link names a channel that isn't there, and which channel it shows instead", () => {
    window.history.pushState({}, "", "/marketing/backlog?channel=Nope");
    show();
    expect(screen.getByText("Channel not found: showing Pillar pages (5)")).toBeInTheDocument();
  });

  it("opens Channel settings from the header", async () => {
    api.step.mockReturnValue(undefined);
    show();
    await userEvent.click(screen.getByRole("button", { name: /Channel settings/ }));
    expect(await screen.findByText(/Pillar pages \(5\): settings/)).toBeInTheDocument();
  });
});
