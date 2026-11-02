import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AccountDetail } from "@/shared/api/generated/model";
import { NowCard } from "./NowCard";

let deals: unknown[];
let engagement: unknown;
let note: unknown;
vi.mock("@/shared/api/generated/accounts/accounts", () => ({
  useGetAccountEngagement: () => ({ data: engagement, isLoading: false }),
  useGetAccountSignals: () => ({ data: { intent: null, warm_intros: [] } }),
}));
vi.mock("@/shared/api/generated/deal-cycle/deal-cycle", () => ({ useGetDealCycle: () => ({ data: { note } }) }));
vi.mock("@/shared/api/generated/deals/deals", () => ({
  useGetDealOptions: () => ({ data: { stages: [{ id: "demo_done", label: "Demo done", group: "active" }, { id: "closed_lost", label: "Closed lost", group: "closed" }] } }),
  useListDeals: () => ({ data: { items: deals }, isLoading: false }),
}));

const account = (patch: Partial<AccountDetail> = {}) => ({ id: "a1", name: "Acme", owner: { id: "u1", name: "Alex" }, sdr: null, prospect_count: 3, is_customer: false, ...patch }) as AccountDetail;
const deal = (patch = {}) => ({ id: "d1", name: "Acme - Platform", stage: "demo_done", next_step: "Call them", next_step_due_at: null, engagement: { state: "engaged", label: "Engaged", reason: "Both sides active" }, ...patch });
const active = { engagement: { state: "gone_quiet", label: "Gone quiet", reason: "Nothing in 6 weeks", last_rep: { label: "Email sent", at: "2026-10-01T00:00:00Z" }, last_client: null }, committee: [] };
const show = (props: Partial<Parameters<typeof NowCard>[0]> = {}) =>
  render(
    <MemoryRouter>
      <NowCard account={account()} canAssign={false} canEdit={false} isOwner={false} onAssign={vi.fn()} onSequence={vi.fn()} onNote={vi.fn()} {...props} />
    </MemoryRouter>,
  );

describe("NowCard", () => {
  beforeEach(() => {
    deals = [];
    engagement = active;
    note = null;
  });

  it("leads with the open deal, its stage and next step, and offers one button", () => {
    deals = [deal(), deal({ id: "d2", name: "Old deal", stage: "closed_lost" })];
    note = { next_action: "Send the pricing" };
    show({ canEdit: true, isOwner: true });

    expect(screen.getByRole("link", { name: "Acme - Platform" })).toBeInTheDocument();
    expect(screen.getByText(/· Demo done/)).toBeInTheDocument();
    expect(screen.queryByText("Old deal")).not.toBeInTheDocument();
    expect(screen.getByText(/Next: Send the pricing/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open deal" })).toHaveAttribute("href", "/deals/d1");
    expect(screen.queryAllByRole("button")).toHaveLength(0);
  });

  it("says why someone set the status, and nothing when nobody gave a reason", () => {
    const { unmount } = show({ account: account({ account_status_reason: "  Already built internally " }) });
    expect(screen.getByText("Why this status")).toBeInTheDocument();
    expect(screen.getByText(/· Already built internally$/)).toBeInTheDocument();
    unmount();

    show({ account: account({ account_status_reason: null }) });
    expect(screen.queryByText("Why this status")).not.toBeInTheDocument();
  });

  it("marks waiting on us in amber", () => {
    deals = [deal({ engagement: { state: "waiting_on_us", label: "Waiting on us", reason: "They replied" } })];
    show();

    expect(screen.getByText("Waiting on us")).toHaveClass("text-warning");
  });

  it("asks an admin to assign owners when nobody owns it", () => {
    show({ account: account({ owner: null, sdr: null }), canAssign: true, canEdit: true });

    expect(screen.getByRole("button", { name: "Assign owners" })).toBeInTheDocument();
  });

  it("offers an owner a sequence, whose drafts go to review", () => {
    show({ isOwner: true, canEdit: true });

    expect(screen.getByRole("button", { name: "Add people to a sequence" })).toBeInTheDocument();
  });

  it("offers a note instead on a customer", () => {
    show({ account: account({ is_customer: true }), isOwner: true, canEdit: true });

    expect(screen.getByRole("button", { name: "Add a note" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add people to a sequence" })).not.toBeInTheDocument();
  });

  it("doesn't call a customer not started", () => {
    engagement = { engagement: { state: "not_started", label: "Not started", reason: "", last_rep: null, last_client: null }, committee: [] };
    show({ account: account({ is_customer: true }) });

    expect(screen.getByText("A customer, with no open deal.")).toBeInTheDocument();
    expect(screen.queryByText(/Not started/)).not.toBeInTheDocument();
  });

  it("says when nobody has started, and a reader gets no button", () => {
    engagement = { engagement: { state: "not_started", label: "Not started", reason: "", last_rep: null, last_client: null }, committee: [] };
    show();

    expect(screen.getByText("Not started. Nobody has reached anyone here yet.")).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });
});
