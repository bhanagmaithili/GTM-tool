import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { SourcedAccountDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { EvidenceDetails } from "./EvidenceDetails";

const account = (fields: Partial<SourcedAccountDetail>): SourcedAccountDetail =>
  ({
    id: "a", section: "sales", motion: "M1", domain: "acme.com", company_name: "Acme", company_id: null, status: "pending_review", verdict: "Target", tier: "A", icp_fit: 8, intent: 6, confidence: "high", lead_package: "P2",
    possible_duplicate: false, is_test: false, returning: false, routing_notes: [], personas: ["VP Professional Services"], negative_signal_count: 0, negative_signal_types: [], has_full_evidence: true, review_round: 1,
    research: {}, research_history: [], past_context: null, thread: [], deliveries: [], review_loop_state: "none", review_loop_error: null, ...fields,
  }) as SourcedAccountDetail;

function show(value: SourcedAccountDetail) {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <EvidenceDetails account={value} />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

const section = (name: string) => screen.getByRole("heading", { name }).closest("section") as HTMLElement;

describe("Evidence details", () => {
  it("shows every section in the spec's order, saying None observed where empty", () => {
    show(account({}));
    expect(screen.getAllByRole("heading").map((heading) => heading.textContent)).toEqual([
      "Verdict and scores", "Why it fits", "Revenue", "Funding and ownership", "Size and PS team", "Implementation", "Positive signals", "Negative signals", "Careers", "People to reach", "Sources",
    ]);
    expect(within(section("Revenue")).getByText("None observed")).toBeTruthy();
    expect(within(section("Positive signals")).getAllByText("None observed")).toHaveLength(5);
    expect(within(section("Negative signals")).getAllByText("None observed")).toHaveLength(5);
  });

  it("lists every revenue source and marks the one it used", () => {
    show(account({
      revenue_best_value: "$85M", revenue_best_source: "Company filing",
      research: { revenue_metrics: [
        { value: "$40M", metric: "estimated revenue", period: "2024", source_name: "Growjo", source_url: "https://growjo.example", as_of: "2024-06" },
        { value: "$85M", metric: "revenue", period: "FY2023", source_name: "Company filing", source_url: "https://sec.example", as_of: "2023-12" },
      ] },
    }));
    const rows = within(section("Revenue")).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(rows[1].textContent).not.toContain("Used");
    expect(rows[2].textContent).toContain("Used");
    expect((within(rows[1]).getByRole("link", { name: "Growjo" }) as HTMLAnchorElement).href).toBe("https://growjo.example/");
  });

  it("shows each signal's detail, date and link, and turns pink only with a negative one", () => {
    const signal = { detail: "Building an AI agent", date: "2024-07", source_url: "https://a.example/ai" };
    show(account({ negative_signal_count: 1, research: { negative_signals: { internal_ai_overlap: [signal] }, positive_signals: { ps_impl_hiring: [{ detail: "Six roles", source_url: "javascript:alert(1)" }] } } }));
    const negative = section("Negative signals");
    expect(negative.className).toContain("pink");
    expect(within(negative).getByText(/Building an AI agent/).textContent).toContain("2024-07");
    expect(within(negative).getByRole("link", { name: "a.example/ai" })).toBeTruthy();
    expect(section("Positive signals").className).not.toContain("pink");
    expect(within(section("Positive signals")).queryByRole("link")).toBeNull();
  });

  const comment = (text: string, id: string) => ({ id, type: "text", purpose: "comment", text, round: 1, has_audio: false, transcript_status: "none", transcript_error: null, created_at: "2026-11-01T10:00:00", author: { id: "u", name: "Annie" } });

  it("puts what people said first, with its links, and a research request as one quiet line", () => {
    show(account({ thread: [comment("refresh evidence", "c1"), comment("Check https://acme.com/team, please", "c2"), comment("refresh evidence", "c3")] as SourcedAccountDetail["thread"] }));
    expect(screen.getAllByRole("heading")[0].textContent).toBe("1 comment");
    const comments = section("1 comment");
    expect((within(comments).getByRole("link", { name: "acme.com/team" }) as HTMLAnchorElement).target).toBe("_blank");
    expect(within(comments).queryByText(/refresh evidence/)).toBeNull();
    expect(within(comments).getByText(/Research requested 2 times, last by Annie/)).toBeTruthy();
  });

  it("shows only the quiet line when a button is all that's asked, and no comment heading", () => {
    show(account({ thread: [comment("refresh evidence", "c1")] as SourcedAccountDetail["thread"] }));
    expect(screen.getAllByRole("heading")[0].textContent).toBe("Verdict and scores");
    expect(screen.getByText(/Research requested by Annie/)).toBeTruthy();
    expect(screen.queryByText("refresh evidence")).toBeNull();
  });

  it("links the addresses in what changed between rounds", () => {
    const before = { careers: { top_roles: [{ url: "https://a.example/old", title: "Old role" }] } };
    const after = { careers: { top_roles: [{ url: "https://a.example/new", title: "New role" }] } };
    show(account({ research: after, research_history: [{ research: before }] }));
    const history = section("Review history");
    expect((within(history).getByRole("link", { name: "a.example/new" }) as HTMLAnchorElement).href).toBe("https://a.example/new");
    expect((within(history).getByRole("link", { name: "a.example/old" }) as HTMLAnchorElement).rel).toContain("noopener");
    expect(history.textContent).toContain("New role");
  });

  it("keeps to target titles, with no contacts", () => {
    show(account({ research: { contacts: [{ name: "Dana Lee", email: "dana@acme.com" }] } }));
    const people = section("People to reach");
    expect(within(people).getByText("VP Professional Services")).toBeTruthy();
    expect(within(people).getByText("P2")).toBeTruthy();
    expect(screen.queryByText(/Dana Lee/)).toBeNull();
  });

  it("still shows what an older result has", () => {
    show(account({ has_full_evidence: false, research: { money: "$50M ARR", employees: "900", key_signals: ["Hiring consultants"] } }));
    expect(within(section("Revenue")).getByText("$50M ARR")).toBeTruthy();
    expect(within(section("Size and PS team")).getByText("900")).toBeTruthy();
    expect(within(section("Positive signals")).getByText("Hiring consultants")).toBeTruthy();
  });

  it("shows past context and review history when there are any", () => {
    show(account({
      returning: true, past_context: { deals: [{ name: "Acme - Beacon", stage: "NOT FIT", lost_reason: "timing" }] }, research: { past_context_summary: "Lost on timing", changes: ["PS team is 55"], employees: "1000" }, research_history: [{ research: { employees: "900" } }], review_round: 2,
    }));
    expect(within(section("Past context")).getByText("Lost on timing")).toBeTruthy();
    const history = section("Review history");
    expect(within(history).getByText("What changed in round 2")).toBeTruthy();
    expect(within(history).getByText("PS team is 55")).toBeTruthy();
    expect(within(history).getByText("900").tagName).toBe("DEL");
  });

  it("keeps every earlier version's changes, tucked away", () => {
    show(account({ research: { tier: "A" }, research_history: [{ research: { tier: "C" }, round: 1 }, { research: { tier: "B" }, round: 2 }], review_round: 3 }));
    const history = section("Review history");
    expect(within(history).getByText("What changed in round 3")).toBeTruthy();
    expect(within(history).getByText("What changed in round 2").closest("summary")).toBeTruthy();
    expect(within(history).getByText("C").tagName).toBe("DEL");
  });
});
