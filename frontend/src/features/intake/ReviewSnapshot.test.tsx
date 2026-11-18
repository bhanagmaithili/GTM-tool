import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { InboundLead } from "@/shared/api/generated/model";
import { ReviewSnapshot } from "./ReviewSnapshot";

const api = vi.hoisted(() => ({ review: vi.fn() }));
vi.mock("@/shared/api/generated/intake/intake", () => ({ useGetLeadReview: () => api.review() }));

const data = {
  state: { account_id: "a1", account_name: "Shown Co", account_status_label: "In outreach", prospect_id: "p1", prospect_name: "Wes Known", owner: "Olive Owner", sdr: null, on_hold: false, hold_by: null, campaign: "Q4 CFO", campaign_step: 2, campaign_status: "active", blocker: { code: "in_outreach", words: "Wes Known is already in outreach: Q4 CFO, step 2." },
    deals: [{ id: "d1", name: "Shown - Beacon", stage_label: "Negotiation", owner: "Olive Owner", value: 50000, last_activity_at: "2026-11-17T10:00:00Z" }] },
  prospect: { name: "Wes Known", title: "CFO", email: "wes@shown.example" },
  lead: { source: "linkedin_ads:Big Book", campaign: "Big Book", form: "LI backup", message: "Interested again", received_at: "2026-11-19T10:00:00Z" },
};

describe("Review snapshot", () => {
  it("shows the status, deal, campaign, who is assigned, and what this lead says, with links in new tabs", () => {
    api.review.mockReturnValue({ isPending: false, isError: false, data });
    render(<MemoryRouter><ReviewSnapshot lead={{ id: "l1" } as InboundLead} /></MemoryRouter>);
    expect(screen.getByText(/already in outreach: Q4 CFO, step 2/)).toBeTruthy();
    expect(screen.getByText(/AE: Olive Owner · SDR: not assigned/)).toBeTruthy();
    expect(screen.getByText(/Q4 CFO, step 2 \(active\)/)).toBeTruthy();
    expect(screen.getByText(/Negotiation · \$50,000 · owner Olive Owner/)).toBeTruthy();
    expect(screen.getByText("“Interested again”")).toBeTruthy();
    for (const link of screen.getAllByRole("link")) expect(link.getAttribute("target")).toBe("_blank");
  });

  it("still lets the person decide when the details cannot load", () => {
    api.review.mockReturnValue({ isPending: false, isError: true, data: undefined });
    render(<MemoryRouter><ReviewSnapshot lead={{ id: "l1" } as InboundLead} /></MemoryRouter>);
    expect(screen.getByText(/could not load/)).toBeTruthy();
  });
});
