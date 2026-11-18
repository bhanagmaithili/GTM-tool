import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PublishSlotsCard } from "./PublishSlotsCard";

const api = vi.hoisted(() => ({ slots: vi.fn(), change: vi.fn(), me: vi.fn() }));
vi.mock("@/shared/api/generated/content/content", () => ({
  getListContentPublishSlotsQueryKey: () => ["/api/v2/content-pieces/publish-slots"],
  useListContentPublishSlots: () => ({ data: api.slots(), isLoading: false, isError: false, refetch: vi.fn() }),
  useChangeContentPublishSlot: () => ({ mutateAsync: api.change, isPending: false }),
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: api.me() }) }));

const slot = { key: "marketing.social_publish", tool: "LinkedIn post", kinds: ["post"], enabled: false, connected: false, why_not: "The LinkedIn connection isn't saved yet.", settings: {}, setting_names: ["organization_id"] };
const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <PublishSlotsCard />
    </QueryClientProvider>,
  );

describe("PublishSlotsCard", () => {
  beforeEach(() => {
    Object.values(api).forEach((fn) => fn.mockReset());
    api.slots.mockReturnValue([slot]);
    api.change.mockResolvedValue({});
  });

  it("an admin turns a slot ON only after the exact confirmation, and there are no key fields", async () => {
    api.me.mockReturnValue({ is_admin: true });
    show();
    expect(screen.getByText("The LinkedIn connection isn't saved yet.")).toBeInTheDocument();
    expect(screen.queryByLabelText(/key|token|secret/i)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("switch", { name: "LinkedIn post on or off" }));
    expect(api.change).not.toHaveBeenCalled();
    expect(screen.getByText("External sends are held until Rakesh approves. Turn this on only after his word. Keys stay in Settings > Integrations.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Turn it on" }));
    await waitFor(() => expect(api.change).toHaveBeenCalledWith({ key: "marketing.social_publish", data: { enabled: true } }));
  });

  it("turning a slot OFF needs no confirmation", async () => {
    api.me.mockReturnValue({ is_admin: true });
    api.slots.mockReturnValue([{ ...slot, enabled: true, connected: true, why_not: null }]);
    show();
    fireEvent.click(screen.getByRole("switch", { name: "LinkedIn post on or off" }));
    await waitFor(() => expect(api.change).toHaveBeenCalledWith({ key: "marketing.social_publish", data: { enabled: false } }));
  });

  it("a non-admin sees no toggle and no settings fields, only the state", () => {
    api.me.mockReturnValue({ is_admin: false });
    show();
    expect(screen.queryByRole("switch")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save settings" })).not.toBeInTheDocument();
    expect(screen.getByText("Off")).toBeInTheDocument();
    expect(screen.getByText(/organization id: not set/)).toBeInTheDocument();
  });

  it("saves a non-secret setting", async () => {
    api.me.mockReturnValue({ is_admin: true });
    show();
    fireEvent.change(screen.getByLabelText("organization id"), { target: { value: "515605957" } });
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    await waitFor(() => expect(api.change).toHaveBeenCalledWith({ key: "marketing.social_publish", data: { settings: { organization_id: "515605957" } } }));
  });

  it("a Framer slot shows 'Link for CTA button names' as one box; a wrong entry is explained and cannot be saved, a right one is saved as it is typed", async () => {
    api.me.mockReturnValue({ is_admin: true });
    api.slots.mockReturnValue([{ ...slot, key: "marketing.framer_publish", tool: "Framer (website)", setting_names: ["collection", "cta_links"], settings: {} }]);
    show();
    const box = screen.getByLabelText("Link for CTA button names");
    fireEvent.change(box, { target: { value: '{"demo_request": "http://www.beacon.li/contact-us"}' } });
    expect(screen.getByText(/must be a full https:\/\/ address/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save settings" })).toBeDisabled();
    const good = '{"demo_request": "https://www.beacon.li/contact-us"}';
    fireEvent.change(box, { target: { value: good } });
    expect(screen.getByRole("button", { name: "Save settings" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    await waitFor(() => expect(api.change).toHaveBeenCalledWith({ key: "marketing.framer_publish", data: { settings: { cta_links: good } } }));
  });
});
