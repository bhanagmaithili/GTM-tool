import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import LeadInboxPage from "./LeadInboxPage";

const api = vi.hoisted(() => ({ inbox: vi.fn(), access: vi.fn(), auth: vi.fn() }));
vi.mock("@/shared/session/auth", async (original) => ({ ...(await original<typeof import("@/shared/session/auth")>()), useAuth: () => api.auth() }));
vi.mock("@/shared/api/generated/intake/intake", () => ({
  decideInboundLead: vi.fn(),
  overturnNotAFit: vi.fn(),
  useGetLeadInbox: () => api.inbox(),
}));
vi.mock("./useInbox", () => ({ useInboxAccess: () => api.access(), useRefreshInbox: () => vi.fn() }));

const lead = { id: "l1", received_at: "2026-11-18T05:00:00Z", source: "api", status: "pending", side: "unclear", channel_label: "LinkedIn Ads", first_name: "Test", last_name: "SheetFeed", email: "t@x.example", account: null, prospect: null };
const show = (path: string) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider><MemoryRouter initialEntries={[path]}><LeadInboxPage /></MemoryRouter></TooltipProvider>
    </QueryClientProvider>,
  );

describe("the lead inbox in the Marketing workspace", () => {
  beforeEach(() => api.auth.mockReturnValue({ isImpersonating: false, impersonatedUser: null }));

  it("shows an approver Which side?, Accept and Reject there, as it does in Sales", () => {
    api.inbox.mockReturnValue({ isPending: false, isError: false, data: { items: [lead], counts: { pending: 1 }, can_approve: true } });
    api.access.mockReturnValue({ admin: false, addsMarketingLeads: false, triage: true });
    show("/marketing/inbound");
    for (const name of ["History", "Which side?", "Accept", "Not a fit"]) expect(screen.getByRole("button", { name })).toBeTruthy();
  });

  it("shows someone who is not an approver only History", () => {
    api.inbox.mockReturnValue({ isPending: false, isError: false, data: { items: [lead], counts: { pending: 1 }, can_approve: false } });
    api.access.mockReturnValue({ admin: false, addsMarketingLeads: false, triage: false });
    show("/marketing/inbound");
    expect(screen.getByRole("button", { name: "History" })).toBeTruthy();
    for (const name of ["Accept", "Not a fit", "Which side?"]) expect(screen.queryByRole("button", { name })).toBeNull();
  });

  it("says so when you are viewing as someone, where Annie's decisions are off, in every tab", () => {
    api.inbox.mockReturnValue({ isPending: false, isError: false, data: { items: [lead], counts: { pending: 1 }, can_approve: false } });
    api.access.mockReturnValue({ admin: false, addsMarketingLeads: false, triage: false });
    api.auth.mockReturnValue({ isImpersonating: true, impersonatedUser: { name: "Annie" } });
    for (const path of ["/marketing/inbound", "/marketing-inbound", "/partners/marketing-inbound"]) {
      const view = show(path);
      expect(screen.getByRole("status")).toHaveTextContent("Viewing as Annie: decisions are off while you view as someone");
      view.unmount();
    }
  });
});
