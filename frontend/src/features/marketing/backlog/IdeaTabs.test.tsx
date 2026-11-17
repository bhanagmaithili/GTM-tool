import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { IdeaTabs } from "./IdeaTabs";

const api = vi.hoisted(() => ({ items: vi.fn(), accept: vi.fn(), reject: vi.fn(), reopen: vi.fn(), change: vi.fn(), moveUp: vi.fn() }));
vi.mock("./backlogApi", () => ({
  useBacklogItems: (channelId: string | null, status: string) => ({ data: channelId ? api.items(status) : undefined, isLoading: false, error: null }),
  useBacklogItem: () => ({ data: undefined, isLoading: true, error: null }),
  useAcceptBacklogItem: () => ({ mutateAsync: api.accept, isPending: false }),
  useRejectBacklogItem: () => ({ mutateAsync: api.reject, isPending: false }),
  useReopenBacklogItem: () => ({ mutateAsync: api.reopen, isPending: false }),
  useChangeBacklogItem: () => ({ mutateAsync: api.change, isPending: false }),
  useApproveBacklogItem: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDeclineBacklogItem: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));
vi.mock("./ideaApi", () => ({ useMoveUpBacklogItem: () => ({ mutateAsync: api.moveUp, isPending: false }) }));

const counters = { suggested: 1, accepted: 2, scheduled: 1, done: 0, rejected: 1, ever_accepted: 3, ever_rejected: 1, accept_rate: 0.75 };
const channel = { id: "c1", name: "Pillar pages (5)", motion_name: "Be found", owner: { id: "u1", name: "Harika" }, owner_note: null, can_manage: true, counters };
const item = (over = {}) => ({
  id: "i1", channel_id: "c1", channel_name: "Pillar pages (5)", kind: "content_topic", title: "Idea one", why_now: "Rising", evidence: [{ source: "Search Console", ref: "https://x.example/q", excerpt: "12 clicks" }],
  target_phrase: "implementation automation", audience: null, angle: "A sharp angle", suggested_format: null, priority: 2, status: "suggested", source: "agent", source_label: "Agent suggestion", reject_reason: null,
  awaiting_approval: false, can_manage: true, can_approve: false, piece_id: null, created_at: "2026-11-17T00:00:00", updated_at: "2026-11-17T00:00:00", ...over,
});
const byStatus: Record<string, unknown[]> = {};

function show(canAct = true) {
  return render(
    <TooltipProvider>
      <IdeaTabs channel={channel} canAct={canAct} />
    </TooltipProvider>,
  );
}

describe("IdeaTabs", () => {
  beforeEach(() => {
    Object.assign(byStatus, {
      suggested: [item()],
      scheduled: [item({ id: "s1", title: "On a run", status: "scheduled" })],
      accepted: [item({ id: "a1", title: "First up", status: "accepted" }), item({ id: "a2", title: "Second up", status: "accepted" })],
      done: [],
      rejected: [item({ id: "r1", title: "Turned down", status: "rejected", reject_reason: "Off brand" })],
    });
    api.items.mockReset().mockImplementation((status: string) => byStatus[status]);
    for (const fn of [api.accept, api.reject, api.reopen, api.change, api.moveUp]) fn.mockReset().mockResolvedValue({});
  });

  it("shows the idea card with its angle, target query and evidence link, and Accept, Edit, Reject", () => {
    show();
    expect(screen.getByText("A sharp angle")).toBeInTheDocument();
    expect(screen.getByText("implementation automation")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Search Console" })).toHaveAttribute("href", "https://x.example/q");
    expect(screen.getByRole("button", { name: /Accept/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Edit" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Reject/ })).toBeInTheDocument();
  });

  it("accepts from the card", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: /Accept/ }));
    expect(api.accept).toHaveBeenCalledWith("i1");
  });

  it("needs a reason to reject", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: /Reject/ }));
    const send = screen.getByRole("button", { name: "Reject with this reason" });
    expect(send).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox"), "Off brand");
    await userEvent.click(send);
    expect(api.reject).toHaveBeenCalledWith({ id: "i1", reason: "Off brand" });
  });

  it("edits inline", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: "Edit" }));
    const title = screen.getByLabelText("Title");
    await userEvent.clear(title);
    await userEvent.type(title, "A better title");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(api.change).toHaveBeenCalledWith({ id: "i1", data: { title: "A better title", angle: "A sharp angle", target_phrase: "implementation automation" } });
  });

  it("lists Up next in order: scheduled first, the first accepted idea feeds the next run, Move up and Back to review on the rest", async () => {
    show();
    await userEvent.click(screen.getByRole("tab", { name: /Up next/ }));
    const titles = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(titles).toEqual(["On a run", "First up", "Second up"]);
    expect(screen.getAllByText("Feeds the next run")).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: /Move up/ })).toHaveLength(1); // the top idea has nothing above it; a scheduled one is fixed
    await userEvent.click(screen.getByRole("button", { name: /Move up/ }));
    expect(api.moveUp).toHaveBeenCalledWith("a2");
    await userEvent.click(screen.getAllByRole("button", { name: /Back to review/ })[0]!);
    expect(api.reopen).toHaveBeenCalledWith("a1");
  });

  it("shows Used & rejected with the reason and can send a rejected idea back", async () => {
    show();
    await userEvent.click(screen.getByRole("tab", { name: /Used/ }));
    expect(screen.getByText("Rejected: Off brand")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Back to review/ }));
    expect(api.reopen).toHaveBeenCalledWith("r1");
  });

  it("offers no actions to someone who only reads the channel", async () => {
    show(false);
    expect(screen.queryByRole("button", { name: /Accept/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
    await userEvent.click(screen.getByRole("tab", { name: /Up next/ }));
    expect(screen.queryByRole("button", { name: /Move up|Back to review/ })).toBeNull();
  });

  it("offers no actions on an idea the viewer cannot manage even when the channel allows it", () => {
    byStatus.suggested = [item({ can_manage: false })];
    show();
    expect(screen.queryByRole("button", { name: /Accept/ })).toBeNull();
  });
});
