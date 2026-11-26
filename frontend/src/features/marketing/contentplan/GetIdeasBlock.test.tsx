import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { GetIdeasBlock } from "./GetIdeasBlock";
import type { SlotItem } from "./planApi";

const h = vi.hoisted(() => ({
  ask: vi.fn(),
  channels: [{ id: "c1", name: "Blog articles", can_manage: true, running: false }] as Record<string, unknown>[],
  ready: { ready: true, message: null } as { ready: boolean; message: string | null },
  items: { accepted: [{ id: "i1", title: "Why services teams lose margin" }], suggested: [{ id: "i2", title: "Which phase slips most?" }] } as Record<string, { id: string; title: string }[]>,
}));
vi.mock("@/features/marketing/backlog/backlogApi", () => ({
  useBacklogChannels: () => ({ data: h.channels }),
  useSuggestStatus: () => ({ data: h.ready }),
  useBacklogItems: (_id: string | null, status: string) => ({ data: h.items[status] ?? [] }),
  useAskForSuggestions: () => ({ mutate: h.ask, isPending: false }),
}));

const item = (more: Partial<SlotItem> = {}) => ({ run_id: "r1", channel: "Blog articles", slot_state: "to_plan", ...more }) as SlotItem;

describe("GetIdeasBlock", () => {
  beforeEach(() => {
    h.ask.mockReset();
    h.channels = [{ id: "c1", name: "Blog articles", can_manage: true, running: false }];
    h.ready = { ready: true, message: null };
  });
  it("lists the channel's ideas, Up next first, and one click fills the topic", async () => {
    const onTopic = vi.fn();
    render(<GetIdeasBlock item={item()} onTopic={onTopic} />);
    const chips = screen.getAllByRole("button").filter((b) => b.textContent !== "Get ideas");
    expect(chips.map((b) => b.textContent)).toEqual(["Why services teams lose margin", "Which phase slips most?"]);
    await userEvent.click(chips[1]);
    expect(onTopic).toHaveBeenCalledWith("Which phase slips most?");
  });
  it("asks the Marketing agent for the slot's channel", async () => {
    render(<GetIdeasBlock item={item()} onTopic={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Get ideas" }));
    expect(h.ask.mock.calls[0][0]).toBe("c1");
  });
  it("says why it cannot ask: not switched on, already running, or not this person's channel", () => {
    h.ready = { ready: false, message: "Suggestions from the Marketing agent aren't switched on yet." };
    const off = render(<GetIdeasBlock item={item()} onTopic={vi.fn()} />);
    expect((screen.getByRole("button", { name: "Get ideas" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/aren't switched on yet/)).toBeTruthy();
    off.unmount();
    h.ready = { ready: true, message: null };
    h.channels = [{ id: "c1", name: "Blog articles", can_manage: true, running: true }];
    const running = render(<GetIdeasBlock item={item()} onTopic={vi.fn()} />);
    expect((screen.getByRole("button", { name: "Get ideas" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/already working on ideas/)).toBeTruthy();
    running.unmount();
    h.channels = [{ id: "c1", name: "Blog articles", can_manage: false, running: false }];
    render(<GetIdeasBlock item={item()} onTopic={vi.fn()} />);
    expect((screen.getByRole("button", { name: "Get ideas" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/Only this channel's owner/)).toBeTruthy();
  });
  it("is hidden for a started slot, a project, and a channel the backlog does not know", () => {
    const started = render(<GetIdeasBlock item={item({ slot_state: "triggered" })} onTopic={vi.fn()} />);
    expect(screen.queryByRole("region", { name: "Get ideas" })).toBeNull();
    started.unmount();
    const project = render(<GetIdeasBlock item={item({ project: true })} onTopic={vi.fn()} />);
    expect(screen.queryByRole("region", { name: "Get ideas" })).toBeNull();
    project.unmount();
    render(<GetIdeasBlock item={item({ channel: "Unknown channel" })} onTopic={vi.fn()} />);
    expect(screen.queryByRole("region", { name: "Get ideas" })).toBeNull();
  });
});
