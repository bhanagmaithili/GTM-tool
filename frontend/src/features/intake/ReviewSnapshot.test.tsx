import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { InboundLead } from "@/shared/api/generated/model";
import { ReviewSnapshot } from "./ReviewSnapshot";

const api = vi.hoisted(() => ({ review: vi.fn(), me: vi.fn(), routing: vi.fn() }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: api.me() }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Sam SDR" }] }) }));
vi.mock("@/shared/api/legacy", () => ({ assignAccounts: vi.fn() }));
vi.mock("@/shared/api/generated/intake/intake", () => ({ useGetLeadReview: () => api.review(), useGetLeadRouting: () => ({ data: api.routing() }) }));

const data = {
  state: { account_id: "a1", account_name: "Shown Co", account_status_label: "In outreach", prospect_id: "p1", prospect_name: "Wes Known", owner: "Olive Owner", sdr: null, on_hold: false, hold_by: null, campaign: "Q4 CFO", campaign_step: 2, campaign_status: "active", blocker: { code: "in_outreach", words: "Wes Known is already in outreach: Q4 CFO, step 2." },
    deals: [{ id: "d1", name: "Shown - Beacon", stage_label: "Negotiation", owner: "Olive Owner", value: 50000, last_activity_at: "2026-11-17T10:00:00Z" }] },
  last_touch_at: "2026-11-17T10:00:00Z", last_touch_kind: "call", last_touch_by: "Olive Owner",
  prospect: { name: "Wes Known", title: "CFO", email: "wes@shown.example" },
  lead: { source: "linkedin_ads:Big Book", campaign: "Big Book", form: "LI backup", message: "Interested again", received_at: "2026-11-19T10:00:00Z" },
};

describe("Review snapshot", () => {
  beforeEach(() => {
    api.me.mockReturnValue({ is_admin: false, view_only: false });
    api.routing.mockReturnValue(undefined);
  });

  it("shows the status, deal, campaign, who is assigned, and what this lead says, with links in new tabs", () => {
    api.review.mockReturnValue({ isPending: false, isError: false, data });
    render(<MemoryRouter><ReviewSnapshot lead={{ id: "l1" } as InboundLead} /></MemoryRouter>);
    expect(screen.getByText(/already in outreach: Q4 CFO, step 2/)).toBeTruthy();
    expect(screen.getByText("AE: Olive Owner")).toBeTruthy();
    expect(screen.getByText("SDR: not assigned")).toBeTruthy();
    expect(screen.getByText(/Q4 CFO, step 2 \(active\)/)).toBeTruthy();
    expect(screen.getByText(/Negotiation · \$50,000 · owner Olive Owner/)).toBeTruthy();
    expect(screen.getByText(/call by Olive Owner/)).toBeTruthy();
    expect(screen.getByText("“Interested again”")).toBeTruthy();
    for (const link of screen.getAllByRole("link")) expect(link.getAttribute("target")).toBe("_blank");
  });

  it("still lets the person decide when the details cannot load", () => {
    api.review.mockReturnValue({ isPending: false, isError: true, data: undefined });
    render(<MemoryRouter><ReviewSnapshot lead={{ id: "l1" } as InboundLead} /></MemoryRouter>);
    expect(screen.getByText(/could not load/)).toBeTruthy();
  });

  it("offers Assign SDR on an empty slot of a Marketing Inbound account to someone who may, and not otherwise", () => {
    api.review.mockReturnValue({ isPending: false, isError: false, data: { ...data, state: { ...data.state, account_marketing: true } } });
    const view = render(<MemoryRouter><ReviewSnapshot lead={{ id: "l1" } as InboundLead} /></MemoryRouter>);
    expect(screen.getByRole("button", { name: "Assign SDR" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Assign AE" })).toBeNull();
    view.unmount();
    api.review.mockReturnValue({ isPending: false, isError: false, data: { ...data, state: { ...data.state, account_marketing: false } } });
    render(<MemoryRouter><ReviewSnapshot lead={{ id: "l1" } as InboundLead} /></MemoryRouter>);
    expect(screen.queryByRole("button", { name: /Assign/ })).toBeNull();
    expect(screen.getByText(/ask an admin/)).toBeTruthy();
  });

  it("offers the round-robin pick as one click for the empty SDR slot", () => {
    api.routing.mockReturnValue({ assignee: { id: "u9", name: "Mahesh" }, role: "sdr", detail: "Next in the rotation for accounts in the US." });
    api.review.mockReturnValue({ isPending: false, isError: false, data: { ...data, state: { ...data.state, account_marketing: true } } });
    render(<MemoryRouter><ReviewSnapshot lead={{ id: "l1" } as InboundLead} /></MemoryRouter>);
    expect(screen.getByRole("button", { name: "Assign SDR: Mahesh (suggested)" })).toBeTruthy();
  });
});
