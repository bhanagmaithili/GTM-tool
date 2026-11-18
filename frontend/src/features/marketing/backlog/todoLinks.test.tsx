import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { TAB_OF_LINK } from "./backlog";
import { IdeaTabs } from "./IdeaTabs";
import { TodoSwitchesCard } from "./TodoSwitchesCard";

const api = vi.hoisted(() => ({ save: vi.fn() }));
vi.mock("./backlogApi", () => ({
  useBacklogItems: (channelId: string | null) => ({ data: channelId ? [] : undefined, isLoading: false, error: null }),
  useBacklogItem: () => ({ data: undefined, isLoading: true, error: null }),
  useAcceptBacklogItem: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useRejectBacklogItem: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useReopenBacklogItem: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useChangeBacklogItem: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useApproveBacklogItem: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDeclineBacklogItem: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));
vi.mock("./ideaApi", () => ({ useMoveUpBacklogItem: () => ({ mutateAsync: vi.fn(), isPending: false }) }));
vi.mock("./todoApi", () => ({ useSaveTodoSettings: () => ({ mutateAsync: api.save, isPending: false }) }));

const counters = { suggested: 1, accepted: 0, scheduled: 0, done: 0, rejected: 0, ever_accepted: 0, ever_rejected: 0, accept_rate: null };
const channel = { id: "c1", name: "Pillar pages (5)", motion_name: "Be found", owner: { id: "u1", name: "Harika" }, owner_note: null, can_manage: true, counters };
const settings = { todo_on: false, auto_suggest_on: false, slot_ready: false, would_ask: 2, would_ask_channels: ["Blog", "Pillar pages (5)"] };

describe("My day links and switches", () => {
  beforeEach(() => api.save.mockReset().mockResolvedValue({}));
  it("a link's tab names open the matching tab", () => {
    expect(TAB_OF_LINK).toEqual({ to_review: "review", up_next: "next", used: "used" });
    render(<TooltipProvider><IdeaTabs channel={channel} canAct={false} initialTab={TAB_OF_LINK.up_next} /></TooltipProvider>);
    expect(screen.getByRole("tab", { name: /Up next/ })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("Nothing up next")).toBeInTheDocument();
  });
  it("without a tab in the link, To review is the tab", () => {
    render(<TooltipProvider><IdeaTabs channel={channel} canAct /></TooltipProvider>);
    expect(screen.getByRole("tab", { name: /To review/ })).toHaveAttribute("aria-selected", "true");
  });
  it("the admin card shows the dry count before the spending switch is turned on, and each switch saves on its own", async () => {
    render(<TodoSwitchesCard settings={settings} />);
    expect(screen.getByText(/would ask 2 channels right now: Blog, Pillar pages \(5\)/)).toBeInTheDocument();
    expect(screen.getByText(/Studio slot is off in Settings/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("switch", { name: /Show ideas to review/ }));
    expect(api.save).toHaveBeenCalledWith({ todo_on: true });
    await userEvent.click(screen.getByRole("switch", { name: /Ask the Marketing agent/ }));
    expect(api.save).toHaveBeenLastCalledWith({ auto_suggest_on: true });
  });
});
