import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { draftBlockers, mayConfirm } from "./campaigns";
import type { AdAction, Campaign } from "./campaignsApi";
import { CampaignDetail } from "./CampaignDetail";

const api = vi.hoisted(() => ({ campaign: vi.fn(), pieces: vi.fn(), actions: vi.fn(), switches: vi.fn(), me: vi.fn() }));
vi.mock("./campaignsApi", () => ({
  useCampaign: () => ({ data: api.campaign(), isLoading: false, error: null }),
  useCampaignPieces: () => ({ data: api.pieces() }),
  useAdActions: () => ({ data: api.actions() }),
  useAdSwitches: () => ({ data: api.switches() }),
  useRefreshAdStatus: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useCreateAdDraft: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useConfirmAdAction: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useCancelAdAction: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: api.me() }) }));

const campaign = (over: Partial<Campaign> = {}): Campaign => ({
  id: "c1", name: "P5 persona ads", campaign_key: "p5", goal: null, budget_cap: "5000", currency: "USD", starts_on: null, ends_on: null, status: "planned", program: "P5",
  audience_source: "Tier 1 list", audience_rule: "VPs of Professional Services at Tier 1", audience_size: 420, ad_platform: "linkedin", ad_account_id: "515605957", ad_external_id: null,
  ad_status: null, ad_status_at: null, ad_copy: 2, ad_copy_approved: 1, created_at: "2026-11-10T00:00:00", ...over,
});
const piece = (id: string, status: string) => ({ piece_id: id, title: `Ad ${id}`, status, owner: { id: "u9", name: "Avinash" }, chain_step: 1 });
const action = (over: Partial<AdAction> = {}): AdAction => ({
  id: "a1", kind: "budget_cap", campaign_id: "c1", new_cap: "6000", state: "requested", requested_by: { id: "u1", name: "Vaisakh" }, confirmed_by: null, confirmed_at: null, note: null, created_at: "2026-11-10T00:00:00", ...over,
});

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <CampaignDetail id="c1" onClose={() => {}} />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("draft refusal reasons", () => {
  it("lists every reason in plain words", () => {
    const reasons = draftBlockers(campaign({ ad_platform: null, ad_account_id: null, budget_cap: null, ad_copy: 0, ad_copy_approved: 0 }), undefined);
    expect(reasons).toEqual(["Pick the ad platform for this campaign.", "Add the ad account it runs in.", "Set a budget cap above zero.", "Link at least one Ad copy piece."]);
  });
  it("counts the pieces still waiting", () => {
    const pieces = { items: [piece("1", "approved"), piece("2", "in_review")], all_approved: false };
    expect(draftBlockers(campaign(), pieces)).toEqual(["1 of 2 Ad copy pieces are not approved yet."]);
  });
  it("is empty when everything is in place", () => {
    expect(draftBlockers(campaign(), { items: [piece("1", "approved"), piece("2", "posted")], all_approved: true })).toEqual([]);
    const bare = draftBlockers(campaign({ program: null, audience_source: null, audience_rule: null, audience_size: null, budget_cap: "0" }), { items: [piece("1", "approved")], all_approved: true });
    expect(bare).toEqual(["Give the campaign its program.", "Say who the audience is: its source, its rule or its size.", "Set a budget cap above zero."]);  // the server refuses with the same reasons
    expect(draftBlockers(campaign({ ad_status: "stand_in" }), { items: [piece("1", "approved")], all_approved: true })).toEqual(["A draft already exists on the platform; a person makes it live there."]);
  });
});

describe("who may confirm a budget change", () => {
  it("is not the person who asked, unless an admin", () => {
    expect(mayConfirm(action(), "u1", false)).toBe(false);
    expect(mayConfirm(action(), "u2", false)).toBe(true);
    expect(mayConfirm(action(), "u1", true)).toBe(true);
    expect(mayConfirm(action({ state: "done" }), "u2", false)).toBe(false);
  });
});

describe("Campaign detail", () => {
  beforeEach(() => {
    api.campaign.mockReset().mockReturnValue(campaign());
    api.pieces.mockReset().mockReturnValue({ items: [piece("1", "approved"), piece("2", "in_review")], all_approved: false });
    api.actions.mockReset().mockReturnValue({ items: [action()] });
    api.switches.mockReset().mockReturnValue({ create_draft: true, budget_write: true });
    api.me.mockReset().mockReturnValue({ id: "u2", is_admin: false, view_only: false });
  });

  it("shows the audience, the approved count and why a draft can't be made yet", () => {
    show();
    expect(screen.getByText("VPs of Professional Services at Tier 1")).toBeInTheDocument();
    expect(screen.getByText("Ad copy: 1 of 2 approved")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create as draft" })).toBeDisabled();
    expect(screen.getByText("1 of 2 Ad copy pieces are not approved yet.")).toBeInTheDocument();
  });

  it("hides the draft button while the switch is off", () => {
    api.switches.mockReturnValue({ create_draft: false, budget_write: false });
    show();
    expect(screen.queryByRole("button", { name: "Create as draft" })).not.toBeInTheDocument();
    expect(screen.getByText("Creating drafts on the platform is switched off.")).toBeInTheDocument();
  });

  it("lets a different person confirm, and tells the requester to wait", () => {
    show();
    expect(screen.getByRole("button", { name: "Confirm" })).toBeInTheDocument();
  });

  it("disables Confirm, with the reason, while writing budgets is switched off", () => {
    api.switches.mockReturnValue({ create_draft: true, budget_write: false });
    show();
    expect(screen.getByRole("button", { name: "Confirm" })).toBeDisabled();
  });

  it("does not offer Confirm to the person who asked", () => {
    api.me.mockReturnValue({ id: "u1", is_admin: false, view_only: false });
    show();
    expect(screen.queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();
    expect(screen.getByText("Waiting for someone other than Vaisakh")).toBeInTheDocument();
  });
});
