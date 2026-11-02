import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

import type { AccountDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { AccountHeader } from "./AccountHeader";

vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: undefined }) }));
vi.mock("@/features/zippy/AskZippy", () => ({ AskZippy: () => null }));
vi.mock("@/features/marketing/useChannels", () => ({ useChannelLabel: () => (value: string) => value }));
const later = vi.hoisted(() => ({ data: null as unknown, bringBack: vi.fn() }));
vi.mock("@/shared/api/generated/accounts/accounts", async (load) => ({
  ...(await load<object>()),
  useGetAccountReviewLater: () => ({ data: later.data }),
  useBringAccountBack: () => ({ mutate: later.bringBack, isPending: false }),
  useSetAccountReviewLater: () => ({ mutate: vi.fn(), isPending: false }),
}));

const account = (patch: Partial<AccountDetail> = {}) =>
  ({ id: "a1", name: "Acme", domain: "acme.example", domain_unresolved: false, industry: "Procurement", employee_count: 3500, headquarters: "Austin", sourcing_tier: null, account_status: "in_progress", agent_intent_score: null, agent_intent_trend: null, high_intent_title: null, lead_origin: null, marketing_channel: null, shared: false, owner: null, sdr: null, icp_score: 0, is_customer: false, ...patch }) as AccountDetail;
const show = (a: AccountDetail, canEdit = false) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <TooltipProvider>
          <AccountHeader account={a} options={undefined} canEdit={canEdit} canMerge={false} canDelete={false} backTo="/accounts" onChangeStatus={vi.fn()} onEditAll={vi.fn()} onHistory={vi.fn()} onDialog={vi.fn()} />
        </TooltipProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );

describe("AccountHeader", () => {
  it("offers Review later to someone who can edit, and says when it's set aside", async () => {
    later.data = null;
    const { unmount } = show(account(), true);
    await userEvent.click(screen.getByRole("button", { name: "More actions" }));
    expect(screen.getByRole("menuitem", { name: "Review later" })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: "Bring back now" })).not.toBeInTheDocument();
    unmount();

    later.data = { on: "2027-02-01", by: { id: "u1", name: "Test Rep" }, note: null };
    show(account(), true);
    expect(screen.getByText(/Review later · /)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "More actions" }));
    expect(screen.getByRole("menuitem", { name: "Change review date" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("menuitem", { name: "Bring back now" }));
    expect(later.bringBack).toHaveBeenCalledWith({ accountId: "a1" });
    later.data = null;
  });

  it("never shows the old score", () => {
    show(account({ icp_score: 0 }));

    expect(screen.queryByText(/Old fit/)).not.toBeInTheDocument();
  });

  it("says Tier and Sourcing 1 only when it has run", () => {
    show(account({ sourcing_tier: "B" }));

    expect(screen.getByText(/Tier B \(Sourcing 1\)/)).toBeInTheDocument();
  });

  it("marks a customer, in place of the origin tag, so there are at most three", () => {
    show(account({ is_customer: true, lead_origin: "marketing" }));

    expect(screen.getByText("Customer")).toBeInTheDocument();
    expect(screen.queryByText(/^Marketing/)).not.toBeInTheDocument();
  });

  it("gives a reader no write controls: read-only stays read-only", async () => {
    show(account());

    expect(screen.queryByRole("button", { name: "Change status" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "More actions" }));
    expect(screen.getByRole("menuitem", { name: /Change history/ })).toBeInTheDocument();
    for (const name of [/Edit all fields/, /Add everyone/, /Pause all/, /Find more contacts/, /Create deal/, /Merge/, /Delete/]) expect(screen.queryByRole("menuitem", { name })).not.toBeInTheDocument();
  });

  it("says Find more contacts uses credits, for an editor", async () => {
    show(account(), true);

    await userEvent.click(screen.getByRole("button", { name: "More actions" }));
    expect(screen.getByRole("menuitem", { name: "Find more contacts (uses credits)" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "Create deal" })).toBeInTheDocument();
  });
});
