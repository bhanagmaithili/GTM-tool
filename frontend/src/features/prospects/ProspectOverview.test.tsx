import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { ProspectDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { ProspectFlags } from "./ProspectFlags";
import { ProspectOverview } from "./ProspectOverview";

vi.mock("@/features/engagement/EngagementPanel", () => ({ EngagementPanel: () => null }));
vi.mock("@/shared/api/generated/accounts/accounts", () => ({
  useGetAccount: () => ({ data: { account_thesis: "Old thesis", why_now: null, beacon_angle: null } }),
}));
vi.mock("@/shared/api/generated/prospects/prospects", () => ({
  useGetProspectEngagement: () => ({ data: undefined, isLoading: false }),
  useGetProspectIntel: () => ({ isLoading: false, data: { research: null, intent: null, signals: [], events: [], deals: [] } }),
}));

const now = new Date("2026-11-01T12:00:00Z");

function prospect(overrides: Partial<ProspectDetail>): ProspectDetail {
  return {
    id: "p1", name: "Pat Lee", email: "pat@acme.example", email_grade: null, email_status: "unknown", email_sendable: true, do_not_contact: false, do_not_contact_reason: null, calls: 0, call_disposition: null, next_followup_at: null, last_touch_at: null, status: null,
    status_reason: null, notes: [], conversation_starter: null, talking_points: [], personalization_notes: null, account: { id: "a1", name: "Acme", domain: "acme.example", status: null }, buying_role: null, persona_match: null, rank: null, role_verified_at: null,
    why_this_person: null, evidence_url: null, left_company_suspected: false, email_other_company: null,
    ...overrides,
  } as ProspectDetail;
}

function show(overrides: Partial<ProspectDetail>) {
  render(
    <MemoryRouter>
      <ProspectOverview prospect={prospect(overrides)} options={undefined} accountHref="/accounts/a1" now={now} />
    </MemoryRouter>,
  );
}

describe("the prospect's overview", () => {
  it("says what the grade rule says, not whether an old flag was set", () => {
    show({});
    expect(screen.getByText("Grade B")).toBeTruthy();
    expect(screen.getByText(/counts as B/)).toBeTruthy();
    expect(screen.queryByText(/may bounce/)).toBeNull();
  });

  it("warns on a low grade", () => {
    show({ email_grade: "C", email_sendable: false });
    expect(screen.getByText("Grade C")).toBeTruthy();
    expect(screen.getByText(/do not send/i)).toBeTruthy();
  });

  it("leads with why prospecting picked them, and evidence", () => {
    show({ buying_role: "champion", why_this_person: "Owns onboarding", evidence_url: "https://example.com/pat" });
    expect(screen.getByText("Owns onboarding")).toBeTruthy();
    expect(screen.getByRole("link", { name: /See the evidence/ }).getAttribute("href")).toBe("https://example.com/pat");
  });

  it("says plainly when the agent hasn't looked", () => {
    show({ buying_role: "champion" });
    expect(screen.getByText(/role comes from their title/)).toBeTruthy();
  });

  it("doesn't say the agent hasn't looked when it filled in their details", () => {
    show({ buying_role: "champion", prospected_at: "2026-11-01T08:47:24Z" });
    expect(screen.getByText(/checked their details on/)).toBeTruthy();
    expect(screen.getByText(/only gives a reason for people it finds itself/)).toBeTruthy();
    expect(screen.queryByText(/hasn't looked/)).toBeNull();
  });

  it("labels the old prep and old account brief as older research", () => {
    show({ conversation_starter: "Congrats on 2024" });
    expect(screen.getByText("Older research")).toBeTruthy();
    expect(screen.getByText("Congrats on 2024")).toBeTruthy();
    expect(screen.getByText("Old thesis")).toBeTruthy();
    expect(screen.queryByText("Call prep")).toBeNull();
  });

  it("says do not contact, and why", () => {
    show({ do_not_contact: true, do_not_contact_reason: "Opted out in the campaign history", email_sendable: false });
    expect(screen.getByText("Opted out in the campaign history")).toBeTruthy();
    expect(screen.getAllByText(/Do not contact/).length).toBeGreaterThan(0);
  });

  it("says when they may have left, and which address", () => {
    show({ email_status: "elsewhere", left_company_suspected: true, email_other_company: "pat@globex.example", email_sendable: false });
    expect(screen.getByText(/pat@globex.example/)).toBeTruthy();
  });
});

describe("flags on a prospect", () => {
  const base = { do_not_contact: false, prospect_status: null, email_status: "unknown", cooldown_until: null };

  it("shows nothing for someone with nothing to flag", () => {
    const { container } = render(<ProspectFlags prospect={base} now={now} />);
    expect(container.textContent).toBe("");
  });

  it("shows why they're held back", () => {
    render(
      <TooltipProvider>
        <ProspectFlags prospect={{ ...base, do_not_contact: true, prospect_status: "pending_review", email_status: "elsewhere", cooldown_until: "2026-12-01" }} now={now} />
      </TooltipProvider>,
    );
    for (const text of ["Do not contact", "Waiting for review", "May have left"]) expect(screen.getByText(text)).toBeTruthy();
    expect(screen.getByText(/Cool-down to/)).toBeTruthy();
  });

  it("drops a cool-down that's over", () => {
    render(<ProspectFlags prospect={{ ...base, cooldown_until: "2026-10-01" }} now={now} />);
    expect(screen.queryByText(/Cool-down/)).toBeNull();
  });
});
