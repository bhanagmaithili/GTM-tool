import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { FramerSlotsCard } from "./FramerSlotsCard";

const api = vi.hoisted(() => ({ slots: vi.fn(), change: vi.fn(), me: vi.fn() }));
vi.mock("@/shared/api/generated/content/content", () => ({
  getListContentPublishSlotsQueryKey: () => ["/api/v2/content-pieces/publish-slots"],
  useListContentPublishSlots: () => ({ data: api.slots(), isLoading: false, isError: false, refetch: vi.fn() }),
  useChangeContentPublishSlot: () => ({ mutateAsync: api.change, isPending: false }),
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: api.me() }) }));

const framer = (key: string, tool: string, over: Record<string, unknown> = {}) => ({ key, tool, kinds: ["page"], enabled: false, connected: false, why_not: "Framer isn't connected yet.", settings: {}, setting_names: [], ...over });
const slots = [
  framer("marketing.framer_publish", "Framer (website)"),
  framer("marketing.framer_comparison", "Framer (Comparison pages)"),
  framer("marketing.framer_articles", "Framer (Blog articles)", { enabled: true, connected: true, why_not: null }),
  framer("marketing.social_publish", "LinkedIn post"),
];
const show = () =>
  render(
    <MemoryRouter>
      <QueryClientProvider client={new QueryClient()}>
        <FramerSlotsCard />
      </QueryClientProvider>
    </MemoryRouter>,
  );

describe("FramerSlotsCard", () => {
  beforeEach(() => {
    Object.values(api).forEach((fn) => fn.mockReset());
    api.slots.mockReturnValue(slots);
    api.change.mockResolvedValue({});
  });

  it("an admin sees the three Framer switches only, with state and why not", () => {
    api.me.mockReturnValue({ is_admin: true });
    show();
    expect(screen.getAllByRole("switch")).toHaveLength(3);
    expect(screen.queryByRole("switch", { name: "LinkedIn post on or off" })).not.toBeInTheDocument();
    expect(screen.getAllByText("Framer isn't connected yet.")).toHaveLength(2);
    expect(screen.getAllByText("Connected")).toHaveLength(1);
    expect(screen.getByRole("link", { name: /All publish slots/ })).toHaveAttribute("href", "/marketing/publish-slots");
  });

  it("turning a slot on asks first, then calls the same endpoint with that slot's key", async () => {
    api.me.mockReturnValue({ is_admin: true });
    show();
    fireEvent.click(screen.getByRole("switch", { name: "Framer (Comparison pages) on or off" }));
    expect(api.change).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Turn it on" }));
    await waitFor(() => expect(api.change).toHaveBeenCalledWith({ key: "marketing.framer_comparison", data: { enabled: true } }));
  });

  it("a non-admin, and an admin only viewing as someone, sees nothing", () => {
    api.me.mockReturnValue({ is_admin: false });
    const first = show();
    expect(first.container).toBeEmptyDOMElement();
    first.unmount();
    api.me.mockReturnValue({ is_admin: true, view_only: true });
    const second = show();
    expect(second.container).toBeEmptyDOMElement();
  });
});
