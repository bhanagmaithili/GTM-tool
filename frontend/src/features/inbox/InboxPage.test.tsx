import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { InboxCounts, InboxPage as Page } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { InboxPage } from "./InboxPage";

const before: InboxCounts = { action: 1, updates: 2, snoozed: 0 };
const after: InboxCounts = { action: 1, updates: 0, snoozed: 0 };
const page: Page = {
  counts: before,
  items: [
    {
      id: "n1", kind: "records_added", kind_label: "Records added", box: "updates", priority: "fyi", title: "12 prospects added", body: null, link: null, record: null,
      created_at: "2026-10-28T09:00:00Z", read: false, done_at: null, snoozed_until: null, can_accept: false,
    },
  ],
};
vi.mock("@/shared/api/generated/inbox/inbox", async (original) => ({
  ...(await original<typeof import("@/shared/api/generated/inbox/inbox")>()),
  useGetInbox: () => ({ data: page, isLoading: false, error: null, refetch: vi.fn() }),
  useReadEverything: () => ({ isPending: false, mutate: (_vars: unknown, options?: { onSuccess?: (counts: InboxCounts) => void }) => options?.onSuccess?.(after) }),
}));

describe("InboxPage", () => {
  it("marking everything read brings the bell's count down at once, not at its next poll", async () => {
    const client = new QueryClient();
    client.setQueryData(["/api/v2/inbox/counts"], before);
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/inbox?box=updates"]}>
          <TooltipProvider>
            <InboxPage />
          </TooltipProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    await userEvent.click(screen.getByRole("button", { name: "Mark all read" }));

    expect(client.getQueryData(["/api/v2/inbox/counts"])).toEqual(after);
  });

  it("says how many alerts wait in the other workspace", () => {
    page.counts = { ...before, other_workspace: 3 };
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/inbox"]}>
          <TooltipProvider>
            <InboxPage />
          </TooltipProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    page.counts = before;
    expect(screen.getByText(/3 more waiting in your other workspace/)).toBeInTheDocument();
  });
});
