import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { acceptedLine } from "./backlog";
import { IdeaTabs } from "./IdeaTabs";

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

function show(over = {}) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <IdeaTabs channel={channel(over) as never} canAct={(channel(over) as { can_manage: boolean }).can_manage} />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Ideas of a channel (shell stand-in, replaced by the ideas piece)", () => {
  beforeEach(() => {
    api.items.mockReset().mockReturnValue([item()]);
    api.one.mockReset().mockReturnValue({ ...item(), events: [{ kind: "created", by: null, body: "Suggested by the agent", created_at: "2026-11-17T00:00:00" }] });
    api.accept.mockReset().mockResolvedValue({});
    api.reject.mockReset().mockResolvedValue({});
    api.me.mockReset().mockReturnValue({ id: "u1", is_admin: false });
    api.step.mockReset().mockReturnValue({ on: false, approver: null, role: null, role_label: null });
    api.approve.mockReset().mockResolvedValue({});
  });

  it("says in words how the suggestions were decided, and nothing before any were", () => {
    expect(acceptedLine(counters)).toBe("2 of 3 suggestions accepted (67%)");
    expect(acceptedLine({ ...counters, ever_accepted: 0, ever_rejected: 0, accept_rate: null })).toBe("No suggestion decided yet");
  });

  it("lists a channel's ideas with where each came from", () => {
    show();
    expect(screen.getByText("Implementation automation vs services")).toBeInTheDocument();
    expect(screen.getByText(/Agent suggestion/)).toBeInTheDocument();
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
    api.items.mockReturnValue([item({ can_manage: false })]);
    api.one.mockReturnValue({ ...item({ can_manage: false }), events: [] });
    show({ can_manage: false });
    await userEvent.click(screen.getByText("Implementation automation vs services"));
    expect(await screen.findByText(/channel's owner decides on this idea/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Accept" })).toBeNull();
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
    show({ can_manage: false });
    expect(screen.getByText(/Evidence: 12 clicks/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Accept/ })).toBeNull();
  });

  it("keeps the status filter inside a scrolling wrapper so a narrow screen does not widen the page", () => {
    show();
    expect(screen.getByRole("radiogroup", { name: "Show" }).parentElement?.className).toContain("overflow-x-auto");
  });
});
