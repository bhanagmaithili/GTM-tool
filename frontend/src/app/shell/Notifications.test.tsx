import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { MARKETING_EMPTY, Notifications, SALES_EMPTY } from "./Notifications";

let me: { role: string; home_workspace: string } = { role: "ae", home_workspace: "sales" };
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: me }) }));
vi.mock("@/shared/api/generated/inbox/inbox", () => ({
  useGetInboxCounts: () => ({ data: { action: 0, updates: 0 } }),
  useGetInbox: () => ({ data: { items: [] }, isLoading: false }),
}));
vi.mock("@/features/inbox/useInboxActions", () => ({ useInboxActions: () => ({}) }));

const open = () => {
  const view = render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter>
          <Notifications />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Inbox" }));
  return view;
};

describe("the bell's empty state", () => {
  beforeEach(() => {
    me = { role: "ae", home_workspace: "sales" };
  });

  it("says Marketing's words to a Marketing person", () => {
    for (const role of ["marketing", "marketing_head"]) {
      me = { role, home_workspace: "marketing" };
      const { unmount } = open();
      expect(screen.getByText(MARKETING_EMPTY)).toBeInTheDocument();
      expect(screen.queryByText(SALES_EMPTY)).not.toBeInTheDocument();
      unmount();
    }
  });

  it("keeps Sales' words exactly for a Sales person and for a Partnerships person", () => {
    expect(SALES_EMPTY).toBe("Reminders and alerts about your prospects and deals show up here.");
    for (const workspace of ["sales", "partner"]) {
      me = { role: "ae", home_workspace: workspace };
      const { unmount } = open();
      expect(screen.getByText(SALES_EMPTY)).toBeInTheDocument();
      expect(screen.queryByText(MARKETING_EMPTY)).not.toBeInTheDocument();
      unmount();
    }
  });
});
