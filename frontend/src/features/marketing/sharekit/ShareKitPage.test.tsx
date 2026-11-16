import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { ShareKitPage } from "./ShareKitPage";

const api = vi.hoisted(() => ({ kit: vi.fn(), click: vi.fn(), chat: vi.fn(), change: vi.fn(), me: vi.fn() }));
vi.mock("@/shared/api/generated/share-kit/share-kit", () => ({
  useGetShareKit: () => ({ data: api.kit(), isLoading: false, error: null }),
  useGetShareKitSummary: () => ({ data: { items: [], teams: [{ team: "ae", label: "Account executives", copies: 3, shared_people: 2 }] } }),
  useClickShareKitItem: () => ({ mutateAsync: api.click, isPending: false }),
  usePostShareKitToChat: () => ({ mutateAsync: api.chat, isPending: false }),
  useChangeShareKitItem: () => ({ mutateAsync: api.change, isPending: false }),
  usePutShareKitSettings: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useCreateShareKitItem: () => ({ mutateAsync: vi.fn(), isPending: false }),
  getGetShareKitQueryKey: () => ["kit"],
  getGetShareKitSummaryQueryKey: () => ["kit-summary"],
}));
vi.mock("@/shared/api/generated/content/content", () => ({ useListContentPieces: () => ({ data: [], isLoading: false }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: api.me() }) }));

const item = (over = {}) => ({
  id: "k1", title: "Our launch post", text: "We shipped it.", link: "https://beacon.li/launch", my_link: "https://beacon.li/launch?utm_source=share&utm_content=launch-by-asha", campaign: null, status: "live",
  piece_id: null, i_shared: false, chat_posted_at: null, chat_space_name: null, created_at: "2026-11-16T09:00:00", can_change: false, ...over,
});

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <ShareKitPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Share kit", () => {
  beforeEach(() => {
    api.click.mockReset().mockResolvedValue({});
    api.chat.mockReset().mockResolvedValue({});
    api.me.mockReset().mockReturnValue({ id: "u1", is_admin: false });
    Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } });
  });

  it("shows staff the kit read-only: copy buttons and I shared it, but no marketing controls", async () => {
    api.kit.mockReset().mockReturnValue({ items: [item()], can_edit: false, chat_space_name: null });
    show();
    expect(screen.getByText("Our launch post")).toBeInTheDocument();
    expect(screen.getByText(/Your link: .*utm_source=share/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Post to Chat/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Add from an approved piece/ })).toBeNull();
    expect(screen.queryByText(/Shared by team/)).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: /Copy my link/ }));
    await waitFor(() => expect(api.click).toHaveBeenCalledWith({ itemId: "k1", data: { kind: "copy" } }));
    await userEvent.click(screen.getByRole("button", { name: "I shared it" }));
    await waitFor(() => expect(api.click).toHaveBeenCalledWith({ itemId: "k1", data: { kind: "shared" } }));
  });

  it("gives Marketing the team counts and a Post to Chat button, and says when a person already shared", async () => {
    api.kit.mockReset().mockReturnValue({ items: [item({ can_change: true, i_shared: true })], can_edit: true, chat_space_name: "Staff updates" });
    show();
    expect(screen.getByText(/Account executives: 2 said they shared, 3 copies/)).toBeInTheDocument();
    expect(screen.getByText(/You said you shared it/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Post to Chat" }));
    await waitFor(() => expect(api.chat).toHaveBeenCalledWith({ itemId: "k1", data: { again: false } }));
  });
});
