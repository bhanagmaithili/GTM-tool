import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { acceptedLine } from "./backlog";
import { BacklogPage } from "./BacklogPage";

const api = vi.hoisted(() => ({ channels: vi.fn(), items: vi.fn(), one: vi.fn(), accept: vi.fn(), reject: vi.fn(), add: vi.fn(), ready: vi.fn(), ask: vi.fn(), me: vi.fn(), step: vi.fn(), approve: vi.fn() }));
vi.mock("./backlogApi", () => ({
  useBacklogChannels: () => ({ data: api.channels(), isLoading: false, error: null }),
  useBacklogItems: (channelId: string | null, status: string | null) => ({ data: api.items(channelId, status), isLoading: false, error: null }),
  useBacklogItem: () => ({ data: api.one(), isLoading: false, error: null }),
  useAcceptBacklogItem: () => ({ mutateAsync: api.accept, isPending: false }),
  useRejectBacklogItem: () => ({ mutateAsync: api.reject, isPending: false }),
  useReopenBacklogItem: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useChangeBacklogItem: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useAddBacklogItem: () => ({ mutateAsync: api.add, isPending: false }),
  useSuggestStatus: () => ({ data: api.ready() }),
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
const item = (over = {}) => ({
  id: "i1", channel_id: "c1", channel_name: "Pillar pages (5)", kind: "content_topic", title: "Implementation automation vs services", why_now: "Searches are rising", evidence: [{ source: "Search Console", ref: "https://x.example/q", excerpt: "12 clicks" }],
  target_phrase: "implementation automation", audience: "VP of Professional Services", angle: null, suggested_format: null, priority: 2, status: "suggested", source: "agent", source_label: "Agent suggestion", reject_reason: null,
  awaiting_approval: false, can_manage: true, can_approve: false, piece_id: null, created_at: "2026-11-17T00:00:00", updated_at: "2026-11-17T00:00:00", ...over,
});

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <BacklogPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Backlog", () => {
  beforeEach(() => {
    api.channels.mockReset().mockReturnValue([channel(), channel({ id: "c2", name: "Blog articles", can_manage: false, owner: null, owner_note: "Content lead" })]);
    api.items.mockReset().mockReturnValue([item()]);
    api.one.mockReset().mockReturnValue({ ...item(), events: [{ kind: "created", by: null, body: "Suggested by the agent", created_at: "2026-11-17T00:00:00" }] });
    api.accept.mockReset().mockResolvedValue({});
    api.reject.mockReset().mockResolvedValue({});
    api.me.mockReset().mockReturnValue({ id: "u1", is_admin: false });
    api.step.mockReset().mockReturnValue({ on: false, approver: null, role: null, role_label: null });
    api.approve.mockReset().mockResolvedValue({});
    api.ready.mockReset().mockReturnValue({ ready: false, message: "Suggestions from the Marketing agent aren't switched on yet." });
    api.ask.mockReset().mockResolvedValue({ queued: true, message: "Asked the Marketing agent." });
  });

  it("says in words how the suggestions were decided, and nothing before any were", () => {
    expect(acceptedLine(counters)).toBe("2 of 3 suggestions accepted (67%)");
    expect(acceptedLine({ ...counters, ever_accepted: 0, ever_rejected: 0, accept_rate: null })).toBe("No suggestion decided yet");
  });

  it("lists a channel's ideas with where each came from, and says Suggest more isn't switched on", () => {
    show();
    expect(screen.getByText("Implementation automation vs services")).toBeInTheDocument();
    expect(screen.getByText(/Agent suggestion/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Suggest more/ })).toBeDisabled();
    expect(screen.getByText(/Owner: Harika/)).toBeInTheDocument();
  });

  it("lets the owner accept an idea, and needs a reason to reject one", async () => {
    show();
    await userEvent.click(screen.getByText("Implementation automation vs services"));
    await userEvent.click(await screen.findByRole("button", { name: "Accept" }));
    expect(api.accept).toHaveBeenCalledWith("i1");
    await userEvent.click(screen.getByRole("button", { name: "Reject" }));
    const send = screen.getByRole("button", { name: "Reject with this reason" });
    expect(send).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/Why reject it/), "Already covered");
    await userEvent.click(send);
    expect(api.reject).toHaveBeenCalledWith({ id: "i1", reason: "Already covered" });
  });

  it("shows someone who doesn't own the channel the ideas but not the buttons", async () => {
    api.channels.mockReturnValue([channel({ can_manage: false })]);
    api.items.mockReturnValue([item({ can_manage: false })]);
    api.one.mockReturnValue({ ...item({ can_manage: false }), events: [] });
    show();
    expect(screen.getByRole("button", { name: /Add an idea/ })).toBeDisabled();
    await userEvent.click(screen.getByText("Implementation automation vs services"));
    expect(await screen.findByText(/channel's owner decides on this idea/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Accept" })).toBeNull();
  });

  it("lets the owner ask the agent for ideas once the slot is on, and not before", async () => {
    show();
    expect(screen.getByRole("button", { name: /Suggest more/ })).toBeDisabled();
    api.ready.mockReturnValue({ ready: true, message: null });
    show();
    const button = screen.getAllByRole("button", { name: /Suggest more/ }).find((b) => !(b as HTMLButtonElement).disabled);
    expect(button).toBeDefined();
    await userEvent.click(button!);
    expect(api.ask).toHaveBeenCalledWith("c1");
  });

  it("lets the owner type her own theme on Pillar pages, asks for ideas on it, and shows the box on no other channel", async () => {
    api.ready.mockReturnValue({ ready: true, message: null });
    show();
    const box = screen.getByLabelText("Suggest for my theme");
    const send = screen.getByRole("button", { name: /Suggest for this theme/ });
    expect(send).toBeDisabled(); // nothing typed yet
    await userEvent.type(box, "  Why PS margins shrink ");
    await userEvent.click(send);
    expect(api.ask).toHaveBeenCalledWith({ channelId: "c1", theme: "Why PS margins shrink" });
    await userEvent.click(screen.getByRole("tab", { name: /Blog articles/ }));
    expect(screen.queryByLabelText("Suggest for my theme")).toBeNull();
  });

  it("keeps the theme box switched off while the agent isn't on, and for someone who doesn't own the channel", () => {
    show(); // the slot is off in beforeEach
    expect(screen.getByLabelText("Suggest for my theme")).toBeDisabled();
    api.ready.mockReturnValue({ ready: true, message: null });
    api.channels.mockReturnValue([channel({ can_manage: false })]);
    show();
    expect(screen.getAllByLabelText("Suggest for my theme").every((el) => (el as HTMLInputElement).disabled)).toBe(true);
  });

  it("shows an admin the approval step, and only an admin", () => {
    show();
    expect(screen.queryByLabelText("Approval step for suggestions")).toBeNull();
    api.me.mockReturnValue({ id: "u1", is_admin: true });
    show();
    expect(screen.getByLabelText("Approval step for suggestions")).toBeInTheDocument();
  });

  it("lets the approver approve an idea that waits, and tells the owner it is waiting", async () => {
    api.items.mockReturnValue([item({ awaiting_approval: true, can_approve: true })]);
    api.one.mockReturnValue({ ...item({ awaiting_approval: true, can_approve: true }), events: [] });
    show();
    await userEvent.click(screen.getByText("Implementation automation vs services"));
    await userEvent.click(await screen.findByRole("button", { name: "Approve" }));
    expect(api.approve).toHaveBeenCalledWith("i1");
    expect(screen.queryByRole("button", { name: "Accept" })).toBeNull();
  });

  it("shows the first evidence line and an Accept on the row, so the owner can decide without opening the idea", async () => {
    show();
    expect(screen.getByText(/Evidence: 12 clicks \(Search Console\)/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Accept/ }));
    expect(api.accept).toHaveBeenCalledWith("i1");
  });

  it("gives someone who doesn't own the channel no Accept on the row", () => {
    api.items.mockReturnValue([item({ can_manage: false })]);
    show();
    expect(screen.getByText(/Evidence: 12 clicks/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Accept/ })).toBeNull();
  });

  it("opens on the channel a link names, by name", () => {
    window.history.pushState({}, "", "/marketing/backlog?channel=Blog%20articles");
    show();
    expect(api.items).toHaveBeenLastCalledWith("c2", "suggested");
    window.history.pushState({}, "", "/");
  });

  it("can switch channel", async () => {
    show();
    await userEvent.click(screen.getByRole("tab", { name: /Blog articles/ }));
    expect(api.items).toHaveBeenLastCalledWith("c2", "suggested");
    expect(screen.getByText(/Content lead/)).toBeInTheDocument();
  });

  it("keeps the status filter inside a scrolling wrapper so a narrow screen does not widen the page", () => {
    show();
    expect(screen.getByRole("radiogroup", { name: "Show" }).parentElement?.className).toContain("overflow-x-auto");
  });
});
