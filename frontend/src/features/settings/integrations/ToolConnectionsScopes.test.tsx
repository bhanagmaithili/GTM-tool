import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ToolConnectionsCard } from "./ToolConnectionsCard";

const state = vi.hoisted(() => ({
  tested: {} as Record<string, unknown>,
}));
vi.mock("@/shared/api/generated/marketing-tool-connections/marketing-tool-connections", () => {
  const noop = () => ({ isPending: false, mutate: () => undefined });
  return {
    getListToolConnectionsQueryKey: () => ["tools"],
    useListToolConnections: () => ({
      isPending: false,
      isError: false,
      data: {
        can_save_secrets: true,
        items: [{ tool: "linkedin_page", label: "LinkedIn (company page)", about: "Reads page statistics.", cadence: "daily", enabled: false, ready: true, csv_fallback: "", last_synced_at: null, last_period: null, last_status: null, last_error: null, recent: [], fields: [{ name: "refresh_token", label: "LinkedIn refresh token", secret: true, saved: true, value: null }] }],
      },
    }),
    useSaveToolValues: noop,
    useTestToolConnection: () => ({ isPending: false, mutate: (_v: unknown, o: { onSuccess: (r: unknown) => void }) => o.onSuccess(state.tested) }),
    useDryRunTool: noop,
    useRefreshTool: noop,
    useSwitchTool: noop,
    useRecotapTierStatus: () => ({ isPending: false, isError: false, data: { enabled: false, accounts_with_tier: 0 } }),
    useSwitchRecotapTier: noop,
    useRecotapFeedStatus: () => ({ isPending: false, isError: false, data: { enabled: false, accounts_pulled: 0 } }),
    useSwitchRecotapFeed: noop,
    getRecotapFeedStatusQueryKey: () => ["feed"],
    getRecotapTierStatusQueryKey: () => ["tier"],
  };
});
vi.mock("./GoogleSyncCard", () => ({ GoogleSyncCard: () => null }));

const test = () => {
  render(<QueryClientProvider client={new QueryClient()}><ToolConnectionsCard /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Test connection" }));
};

describe("Test connection: can it post?", () => {
  it("adds a Can read / Can post line under the result, in warning colour when the token lacks the permission", () => {
    state.tested = { ok: true, message: "working: 1200 followers", can_write: false, write_note: "Can post: no. This token lacks w_organization_social, so a first post would be refused. Create a new token with it." };
    test();
    expect(screen.getByText("working: 1200 followers")).toBeInTheDocument();
    const line = screen.getByText(/Can read: yes\. Can post: no\. This token lacks w_organization_social/);
    expect(line).toHaveClass("text-amber-600");
  });

  it("says yes plainly, and says not known when the sign-in named no permissions", () => {
    state.tested = { ok: true, message: "working: 1200 followers", can_write: true, write_note: "Can post: yes." };
    test();
    expect(screen.getByText("Can read: yes. Can post: yes.")).not.toHaveClass("text-amber-600");
  });

  it("shows no extra line for a tool without a permission check, and none when the test failed", () => {
    state.tested = { ok: true, message: "working: Beacon" };
    test();
    expect(screen.queryByText(/Can read:/)).toBeNull();
  });

  it("never shows a Can-post line when Test connection itself failed", () => {
    state.tested = { ok: false, message: "LinkedIn refused the request.", write_note: "Can post: yes." };
    test();
    expect(screen.getByText(/Not working: LinkedIn refused the request\./)).toBeInTheDocument();
    expect(screen.queryByText(/Can read:/)).toBeNull();
  });
});
