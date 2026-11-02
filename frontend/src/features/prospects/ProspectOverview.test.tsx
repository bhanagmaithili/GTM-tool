import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { ProspectDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { ProspectOverview } from "./ProspectOverview";

vi.mock("@/shared/api/generated/accounts/accounts", () => ({
  useGetAccount: () => ({ data: { account_thesis: "Old thesis", why_now: null, beacon_angle: null } }),
}));
vi.mock("@/shared/api/generated/prospects/prospects", () => ({
  useGetProspectEngagement: () => ({ data: undefined, isLoading: false }),
  useGetProspectIntel: () => ({ isLoading: false, data: { research: null, intent: null, signals: [], events: [], deals: [] } }),
  reviewProspect: vi.fn(),
}));
vi.mock("@/shared/api/generated/sequences/sequences", () => ({
  useGetProspectSequences: () => ({ isLoading: false, data: { current: null, past: [], can_enroll: true, blocked: null } }),
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "u1", role: "sdr", is_admin: false, capabilities: [], impersonated_by: null } }) }));
vi.mock("@tanstack/react-query", async (importOriginal) => ({ ...(await importOriginal<typeof import("@tanstack/react-query")>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));

const now = new Date("2026-11-01T12:00:00Z");

function prospect(overrides: Partial<ProspectDetail>): ProspectDetail {
  return {
    id: "p1", name: "Pat Lee", email: "pat@acme.example", email_grade: null, email_status: "unknown", email_sendable: true, do_not_contact: false, do_not_contact_reason: null, calls: 0, call_disposition: null, next_followup_at: null, last_touch_at: null, status: null,
    status_reason: null, notes: [], conversation_starter: null, talking_points: [], personalization_notes: null, account: { id: "a1", name: "Acme", domain: "acme.example", status: null }, buying_role: null, persona_match: null, rank: null, role_verified_at: null,
    why_this_person: null, evidence_url: null, left_company_suspected: false, email_other_company: null,
    ...overrides,
  } as ProspectDetail;
}

function show(overrides: Partial<ProspectDetail>, { reviewer = false } = {}) {
  render(
    <TooltipProvider>
      <MemoryRouter>
        <ProspectOverview
          prospect={prospect(overrides)}
          options={undefined}
          accountHref="/accounts/a1"
          now={now}
          reviewer={reviewer}
          canReview={reviewer}
          canCall
          canEdit
          isOwner
          onCall={vi.fn()}
          onCallStep={vi.fn()}
          onTouchStep={vi.fn()}
          onSequence={vi.fn()}
          onComment={vi.fn()}
        />
      </MemoryRouter>
    </TooltipProvider>,
  );
}

describe("the prospect's overview", () => {
  it("says plainly when nobody has reached them", () => {
    show({});
    expect(screen.getByText(/Not started/)).toBeTruthy();
  });

  it("leads with why prospecting picked them, and evidence", () => {
    show({ buying_role: "champion", why_this_person: "Owns onboarding", evidence_url: "https://example.com/pat" });
    expect(screen.getByText("Owns onboarding")).toBeTruthy();
    expect(screen.getByRole("link", { name: /Evidence/ }).getAttribute("href")).toBe("https://example.com/pat");
  });

  it("is brief when the role only comes from their title", () => {
    show({ buying_role: "champion", title: "VP Services" });
    expect(screen.getByText("Role from their title.")).toBeTruthy();
  });

  it("doesn't credit a title they don't have", () => {
    show({ buying_role: "adjacent", title: null });
    expect(screen.queryByText("Role from their title.")).toBeNull();
  });

  it("says when prospecting checked them", () => {
    show({ buying_role: "champion", prospected_at: "2026-11-01T08:47:24Z" });
    expect(screen.getByText(/checked their details on/)).toBeTruthy();
  });

  it("keeps the old prep and old account brief closed as older research", () => {
    show({ conversation_starter: "Congrats on 2024", talking_points: ["Congrats on 2024", "A second point"] });
    expect(screen.getByText(/Older research \(before the agents/)).toBeTruthy();
    expect(screen.getByText("Old thesis")).toBeTruthy();
    // A talking point that only repeats the opener doesn't show twice.
    expect(screen.getAllByText("Congrats on 2024")).toHaveLength(1);
  });

  it("says do not contact, and why", () => {
    show({ do_not_contact: true, do_not_contact_reason: "Opted out in the campaign history", email_sendable: false });
    expect(screen.getByText(/Opted out in the campaign history/)).toBeTruthy();
  });

  it("says when they may have left, and which address", () => {
    show({ email_status: "elsewhere", left_company_suspected: true, email_other_company: "pat@globex.example", email_sendable: false });
    expect(screen.getByText(/pat@globex.example/)).toBeTruthy();
  });

  it("shows a domain that doesn't match to reviewers, and doesn't trouble a rep with it", () => {
    show({ domain_mismatch: true }, { reviewer: true });
    expect(screen.getByText(/isn't one of the account's/)).toBeTruthy();
  });

  it("keeps the mapping check from a rep", () => {
    show({ domain_mismatch: true });
    expect(screen.queryByText(/isn't one of the account's/)).toBeNull();
  });
});
