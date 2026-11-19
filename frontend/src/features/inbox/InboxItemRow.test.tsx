import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { InboxItem } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { InboxItemRow } from "./InboxItemRow";
import type { useInboxActions } from "./useInboxActions";

const item = (more: Partial<InboxItem>): InboxItem => ({
  id: "n1", kind: "ownership_health", kind_label: "Ownership health", box: "updates", priority: "normal", title: "Ownership health", body: "3 accounts", link: null, record: null,
  created_at: "2026-11-19T09:00:00Z", read: false, done_at: null, snoozed_until: null, can_accept: false, ...more,
});

function show(row: InboxItem) {
  const open = vi.fn();
  const actions = { open, accept: { isPending: false, mutate: vi.fn() }, restore: { mutate: vi.fn() }, snooze: { mutate: vi.fn() }, done: { mutate: vi.fn() } } as unknown as ReturnType<typeof useInboxActions>;
  render(
    <TooltipProvider>
      <ul>
        <InboxItemRow item={row} actions={actions} now={new Date("2026-11-19T10:00:00Z")} />
      </ul>
    </TooltipProvider>,
  );
  return open;
}

describe("InboxItemRow", () => {
  it("opens what it is about when it has a link", async () => {
    const open = show(item({ link: "/ownership-health" }));
    const button = screen.getByRole("button", { name: /Ownership health/ });
    expect(button).toBeEnabled();
    await userEvent.click(button);
    expect(open).toHaveBeenCalledTimes(1);
    expect(screen.queryByText(/Nothing to open/)).toBeNull();
  });

  it("has no button that looks live when there is nothing to open, and says so", () => {
    show(item({ link: null }));
    expect(screen.queryByRole("button", { name: /Ownership health/ })).toBeNull();
    expect(screen.getByText(/Nothing to open/)).toBeInTheDocument();
  });

  it("a suggested deal with a link opens it and still offers Create deal", () => {
    show(item({ kind: "meeting_booked_suggest_deal", link: "/prospects/p1", can_accept: true }));
    expect(screen.getByRole("button", { name: /Ownership health/ })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Create deal" })).toBeInTheDocument();
  });
});
