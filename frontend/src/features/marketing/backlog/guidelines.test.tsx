import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { HouseStyleCard } from "../sequences/HouseStyleCard";
import { ChannelSettingsDrawer } from "./ChannelSettingsDrawer";
import { WritingGuidelinesCard } from "./WritingGuidelinesCard";

const auth = vi.hoisted(() => ({ user: { id: "harika" } as { id: string } | null, admin: false }));
vi.mock("@/shared/session/auth", () => ({ useAuth: () => ({ user: auth.user }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { is_admin: auth.admin } }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Harika Manukonda" }, { id: "u2", name: "Raghav Kumar" }] }) }));
const http = vi.hoisted(() => ({ fetch: vi.fn() }));
vi.mock("@/shared/api/http", () => ({ apiFetch: http.fetch }));

const guideline = (over: Record<string, unknown> = {}) => ({ text: "Open with the answer.", edited_by: "Raghav Kumar", edited_at: "2026-11-18T09:00:00", can_edit: true, max_chars: 4000, ...over });
const wrap = (node: React.ReactNode) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>
);

describe("Writing guidelines", () => {
  beforeEach(() => {
    auth.user = { id: "harika" };
    auth.admin = false;
    http.fetch.mockReset().mockImplementation(async (url: string, init?: { method?: string; body?: string }) => {
      if (init?.method === "PUT" && url.endsWith("/guidelines-settings")) return { on: true, house_editor_ids: ["u2"], house_editor_names: ["Raghav Kumar"] };
      if (init?.method === "PUT") return guideline({ text: JSON.parse(init.body ?? "{}").text ?? "", edited_by: "Harika Manukonda" });
      if (url.endsWith("/guidelines-settings")) return { on: false, house_editor_ids: ["u2"], house_editor_names: ["Raghav Kumar"] };
      return guideline();
    });
  });

  it("an editor sees who last edited it and when, and Save sends the text", async () => {
    render(wrap(<WritingGuidelinesCard channelId="c1" />));
    const box = await screen.findByRole("textbox", { name: /Writing guidelines for this channel/ });
    expect(screen.getByText(/Last edited by Raghav Kumar,/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.clear(box);
    await userEvent.type(box, "Short sentences.");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(http.fetch).toHaveBeenCalledWith("/api/v2/marketing-backlog/channels/c1/guidelines", expect.objectContaining({ method: "PUT", body: JSON.stringify({ text: "Short sentences." }) })));
    expect(await screen.findByText(/Last edited by Harika Manukonda,/)).toBeInTheDocument();
  });

  it("someone who cannot edit reads it, with no Save and a line saying who edits", async () => {
    http.fetch.mockResolvedValue(guideline({ can_edit: false }));
    render(wrap(<WritingGuidelinesCard channelId="c1" />));
    const box = await screen.findByRole("textbox", { name: /Writing guidelines for this channel/ });
    expect(box).toHaveAttribute("readonly");
    expect(screen.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
    expect(screen.getByText(/Its owner, a Marketing head or an admin edits it/)).toBeInTheDocument();
  });

  it("says plainly when it cannot be read, and while it is being read", async () => {
    http.fetch.mockRejectedValue(new Error("Forbidden"));
    render(wrap(<WritingGuidelinesCard channelId="c1" />));
    expect(screen.getByText(/Checking the writing guidelines/)).toBeInTheDocument();
    expect(await screen.findByText(/could not be read: Forbidden/)).toBeInTheDocument();
  });

  it("is asked again, per viewed person, when view-as switches", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const show = () => (
      <QueryClientProvider client={client}>
        <WritingGuidelinesCard channelId="c1" />
      </QueryClientProvider>
    );
    const view = render(show());
    await screen.findByRole("textbox", { name: /Writing guidelines/ });
    http.fetch.mockResolvedValue(guideline({ can_edit: false }));
    auth.user = { id: "someone-else" };
    view.rerender(show());
    await waitFor(() => expect(screen.getByRole("textbox", { name: /Writing guidelines/ })).toHaveAttribute("readonly"));
    expect(client.getQueryCache().getAll().map((q) => q.queryKey[q.queryKey.length - 1])).toEqual(expect.arrayContaining(["harika", "someone-else"]));
  });

  it("the house style is read by everyone; only an admin sees the switch and the editors", async () => {
    render(wrap(<HouseStyleCard />));
    expect(await screen.findByRole("textbox", { name: "House style" })).toBeInTheDocument();
    expect(screen.queryByRole("switch", { name: /Send the house style/ })).not.toBeInTheDocument();
  });

  it("an admin turns the sending on and sees who edits the house style", async () => {
    auth.admin = true;
    render(wrap(<HouseStyleCard />));
    const toggle = await screen.findByRole("switch", { name: /Send the house style/ });
    expect(screen.getAllByText("Raghav Kumar").length).toBeGreaterThan(0); // the chip and the line under it
    await userEvent.click(toggle);
    await waitFor(() => expect(http.fetch).toHaveBeenCalledWith("/api/v2/marketing-backlog/guidelines-settings", expect.objectContaining({ method: "PUT", body: JSON.stringify({ on: true }) })));
  });

  it("the Channel settings drawer holds the channel's writing guidelines", async () => {
    const channel = { id: "c1", name: "Pillar Pages", motion_name: "Be found", owner: { id: "u1", name: "Harika" }, owner_note: null, can_manage: true, counters: { suggested: 0, accepted: 0, scheduled: 0, done: 0, rejected: 0, ever_accepted: 0, ever_rejected: 0, accept_rate: null } };
    render(wrap(<ChannelSettingsDrawer channel={channel as never} open onOpenChange={() => undefined} />));
    expect(await screen.findByRole("textbox", { name: /Writing guidelines for this channel/ })).toBeInTheDocument();
  });
});
