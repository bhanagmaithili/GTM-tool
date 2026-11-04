import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { DealDetail, EmailThread } from "@/shared/api/generated/model";

const THREAD: EmailThread = {
  thread_id: "t1", subject: "Kyriba pilot", synced_by: "riley@beacon.li", latest_at: "2026-11-03T10:00:00Z",
  messages: [{
    id: "m1", message_id: "<m1@x>", subject: "Kyriba pilot", from_addr: "dana@kyriba.com", to_addrs: "riley@beacon.li", cc_addrs: null,
    preview: "Hi Riley,", body: `Hi Riley,\n${"Here is a long paragraph about the pilot. ".repeat(40)}\nBest, Dana at the very end\n\nOn Mon, Riley <riley@beacon.li> wrote:\n> Any news?`,
    ai_summary: null, intent: null, at: "2026-11-03T10:00:00Z",
  }],
};  // prettier-ignore

vi.mock("@/shared/api/generated/deals/deals", () => ({
  getListDealEmailsQueryKey: (id: string) => ["deal-emails", id],
  useListDealEmails: () => ({ isLoading: false, error: null, data: [THREAD], refetch: vi.fn() }),
}));
vi.mock("@/shared/api/legacyWork", () => ({ gmailStatus: async () => ({ connected: true, has_send_scope: true }), gmailConnectUrl: vi.fn() }));
vi.mock("@/features/reach/reach", () => ({ useReach: () => ({ email: vi.fn() }) }));

const { DealEmails } = await import("./DealEmails");

describe("DealEmails", () => {
  it("shows the whole email, to its end, with its history a click away (spec 53.3)", async () => {
    const body = THREAD.messages[0].body ?? "";
    render(
      <QueryClientProvider client={new QueryClient()}>
        <DealEmails deal={{ id: "d1", stakeholders: [], account: null, owner: null } as unknown as DealDetail} options={undefined} />
      </QueryClientProvider>,
    );
    await userEvent.click(screen.getByRole("button", { name: /Kyriba pilot/ }));
    expect(screen.getByText(/Best, Dana at the very end/)).toBeInTheDocument();
    expect(body.length).toBeGreaterThan(1000);
    expect(screen.queryByText(/Any news/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show earlier messages" }));
    expect(screen.getByText(/Any news/)).toBeInTheDocument();
  });
});
