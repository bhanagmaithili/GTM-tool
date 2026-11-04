import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { QueueRow, SourcedAccountDetail } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { AccountAccordion } from "./AccountAccordion";
import { ResearchQueue } from "./ResearchQueue";

const api = vi.hoisted(() => ({
  available: [] as string[],
  rows: [] as unknown[],
  params: null as Record<string, unknown> | null,
  account: null as unknown,
  approve: vi.fn(async () => ({ changed: 1, skipped: 0 })),
  comment: vi.fn(async () => ({ changed: 1, skipped: 0 })),
}));

vi.mock("@/shared/session/preferences", async () => {
  const { useState } = await import("react");
  return { usePreference: (_key: string, initial: unknown) => useState(initial) };
});
// Route to Partnerships is offered only to people who work there; these tests are about Sales review.
vi.mock("@/shared/session/me", () => ({ useCan: () => false, useMe: () => ({ data: undefined }) }));
vi.mock("./useRefreshSourcing", () => ({ useRefreshSourcing: () => vi.fn(), reportResult: vi.fn(), reportError: vi.fn() }));
vi.mock("@/shared/api/generated/sourcing/sourcing", () => ({
  useListSourcingQueue: (params: Record<string, unknown>) => {
    api.params = params;
    return { data: { items: api.rows, total: api.rows.length }, isLoading: false, error: null };
  },
  useGetSourcingQueueFacets: () => ({ data: { verdicts: ["Target"], tiers: ["A"], fit_types: [], confidences: [], money_bands: [], ownerships: ["PE-backed"], regions: [], categories: ["HR tech"], negative_types: ["build_vs_buy"], sources: [{ value: "peportfoliothomabravo", label: "PE portfolio: Thoma Bravo" }], rounds: [], available: api.available } }),
  useGetSourcingAccount: () => ({ data: api.account, isLoading: false, error: null }),
  approveSourcedAccounts: api.approve,
  commentOnSourcedAccounts: api.comment,
  ignoreSourcedAccounts: vi.fn(),
}));

const row = (fields: Partial<QueueRow>): QueueRow =>
  ({ id: "a", section: "sales", motion: "M1", domain: "acme.com", company_name: "Acme", status: "pending_review", verdict: "Target", tier: "A", icp_fit: 8, intent: 5, is_test: false, personas: [], negative_signal_count: 0, negative_signal_types: [], ...fields }) as QueueRow;

const detail = (fields: Partial<SourcedAccountDetail>): SourcedAccountDetail => ({ ...row({}), research: {}, research_history: [], thread: [], deliveries: [], routing_notes: [], has_full_evidence: true, ...fields }) as SourcedAccountDetail;

function show(path = "/sales-sourcing") {
  render(
    <MemoryRouter initialEntries={[path]}>
      <TooltipProvider>
        <ResearchQueue section="sales" motion="M1" ignoreDefaults={{ not_a_fit: "2027-04-30", review_later: "2027-01-30" }} />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

const rowOf = (name: string) => screen.getByRole("link", { name }).closest("tr") as HTMLElement;

describe("links in the opened row", () => {
  it("clicks a link without closing the row", () => {
    api.available = [];
    api.rows = [row({ id: "a", company_name: "Acme" })];
    api.account = detail({ id: "a", research: { careers: { top_roles: [{ url: "https://a.example/new", title: "New" }] } }, research_history: [{ research: {} }] });
    show();
    fireEvent.click(within(rowOf("Acme")).getByRole("button", { name: "More details" }));
    fireEvent.click(screen.getAllByRole("link", { name: "a.example/new" })[0]);
    expect(within(rowOf("Acme")).getByRole("button", { name: "Hide details" })).toBeTruthy();
  });
});

const ALL_AVAILABLE = ["icp_fit", "intent", "revenue", "funding", "last_round", "cycle", "ps_hiring", "past_context", "test"];

describe("Research queue", () => {
  beforeEach(() => {
    api.available = ALL_AVAILABLE;
    api.rows = [row({})];
    api.account = detail({});
    api.params = null;
    api.approve.mockClear();
    api.comment.mockClear();
  });

  it("approves an Agency account into the backlog, and offers no Assign here", () => {
    api.rows = [row({ status: "agency_review" })];
    api.account = detail({ status: "agency_review" });
    show();
    const acme = within(rowOf("Acme"));
    expect(acme.queryByRole("button", { name: "Assign to AE" })).toBeNull();
    fireEvent.click(acme.getByRole("button", { name: "Approve" }));
    expect(api.approve).toHaveBeenCalledWith({ ids: ["a"] });
  });

  it("opens the evidence in place on one click, and closes it on the next", () => {
    show();
    expect(screen.queryByRole("heading", { name: "Verdict and scores" })).toBeNull();
    fireEvent.click(within(rowOf("Acme")).getByText("M1"));
    expect(screen.getByRole("heading", { name: "Verdict and scores" })).toBeTruthy();
    fireEvent.click(within(rowOf("Acme")).getByText("M1"));
    expect(screen.queryByRole("heading", { name: "Verdict and scores" })).toBeNull();
  });

  it("approves from the row without opening it", async () => {
    show();
    fireEvent.click(within(rowOf("Acme")).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith({ ids: ["a"] }));
    expect(screen.queryByRole("heading", { name: "Verdict and scores" })).toBeNull();
  });

  it("repeats the decision at the bottom of the evidence", async () => {
    show();
    fireEvent.click(within(rowOf("Acme")).getByText("M1"));
    const buttons = screen.getAllByRole("button", { name: "Approve" });
    expect(buttons).toHaveLength(2);
    fireEvent.click(buttons[1]);
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith({ ids: ["a"] }));
  });

  it("takes keyboard decisions on the row it's pointing at", async () => {
    show();
    fireEvent.keyDown(window, { key: "j" });
    fireEvent.keyDown(window, { key: "Enter" });
    expect(screen.getByRole("heading", { name: "Verdict and scores" })).toBeTruthy();
    fireEvent.keyDown(window, { key: "a" });
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith({ ids: ["a"] }));
  });

  it("offers no decisions on a test row, by mouse or keyboard", () => {
    api.rows = [row({ is_test: true })];
    show();
    expect(within(rowOf("Acme")).queryByRole("button", { name: "Approve" })).toBeNull();
    fireEvent.keyDown(window, { key: "j" });
    fireEvent.keyDown(window, { key: "a" });
    expect(api.approve).not.toHaveBeenCalled();
  });

  it("tints Target and Non-target rows, and colours scores", () => {
    api.rows = [row({}), row({ id: "b", company_name: "Bravo", verdict: "Non-target", icp_fit: 4 }), row({ id: "c", company_name: "Charlie", verdict: "Needs review" })];
    show();
    expect(rowOf("Acme").className).toContain("bg-tag-green-bg");
    expect(rowOf("Bravo").className).toContain("bg-tag-red-bg");
    expect(rowOf("Charlie").className).not.toMatch(/bg-tag-(green|red)-bg/);
    expect(within(rowOf("Bravo")).getByText("4/10").parentElement?.className).toContain("tag-red");
    expect(within(rowOf("Acme")).getByText("8/10").parentElement?.className).toContain("tag-green");
  });

  it("flags negative signals with a count, and shows revenue and ownership on the row", () => {
    api.rows = [row({ negative_signal_count: 2, negative_signal_types: ["build_vs_buy", "ps_cs_contraction"], revenue_best_value: "$85M", revenue_best_source: "Filing", ownership: "PE-backed", owner_or_investors: "Vista", last_round_date: "2024-08-01" })];
    show();
    const cells = within(rowOf("Acme"));
    expect(cells.getByText("2")).toBeTruthy();
    expect(cells.getByText("$85M · Filing")).toBeTruthy();
    expect(cells.getByText("PE-backed · Vista 2024-08")).toBeTruthy();
  });

  it("reads every filter from the link, with one value per category", () => {
    show("/sales-sourcing?verdict=Target&fit=Direct&icp=8&intent=6&band=x&ownership=PE-backed&revenue=50000000&funding=10000000&round_within=12&cycle=6&category=HR%20tech&category=Fintech&negative=any&ps_hiring=1&past=1&source=SRC-3&round=2&region=NA&sort=revenue");
    expect(api.params).toMatchObject({
      section: "sales", motion: "M1", verdict: "Target", fit_type: "Direct", min_icp_fit: 8, min_intent: 6, money_band: "x", ownership: "PE-backed", min_revenue_usd: 50_000_000, min_funding_usd: 10_000_000, round_within_months: 12, min_impl_months: 6,
      category: ["HR tech", "Fintech"], negative: "any", ps_hiring: true, has_past_context: true, source: "SRC-3", round: 2, region: "NA", sort: "revenue",
    });
    // A filter behind "More filters" keeps that row open, so it can be seen and cleared.
    expect(screen.getByRole("button", { name: /Fewer filters/ })).toBeTruthy();
  });

  it("doesn't offer a filter with nothing to find, unless a link has set it", () => {
    api.available = ["icp_fit"];
    show();
    expect(screen.getByRole("combobox", { name: "ICP fit" })).toBeTruthy();
    expect(screen.queryByRole("combobox", { name: "Intent" })).toBeNull();
    expect(screen.queryByRole("combobox", { name: "Fit type" })).toBeNull();
    expect(screen.queryByText("Show test runs")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /More filters/ }));
    expect(screen.queryByRole("combobox", { name: "Round" })).toBeNull();
    expect(screen.queryByRole("combobox", { name: "Best revenue" })).toBeNull();
    expect(screen.queryByText("Has past context")).toBeNull();
    const source = screen.getByRole("combobox", { name: "Source" });
    expect(within(source).getByRole("option", { name: "PE portfolio: Thoma Bravo" })).toBeTruthy();
  });

  it("keeps a filter a link has set, so it can be seen and cleared", () => {
    api.available = [];
    show("/sales-sourcing?round=2&intent=6");
    expect(screen.getByRole("combobox", { name: "Round" })).toBeTruthy();
    expect(screen.getByRole("combobox", { name: "Intent" })).toBeTruthy();
    expect(screen.queryByRole("combobox", { name: "ICP fit" })).toBeNull();
  });

  it("shows a source by its readable name, with Studio's ID behind it", () => {
    api.rows = [row({ source_id: "m1_pe_portfolio_thomabravo", source_label: "PE portfolio: Thoma Bravo" })];
    show();
    expect(within(rowOf("Acme")).getByText("PE portfolio: Thoma Bravo").getAttribute("title")).toBe("m1_pe_portfolio_thomabravo");
  });

  it("keeps the extra filters tucked away until asked", () => {
    show();
    expect(screen.queryByRole("combobox", { name: "Ownership" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /More filters/ }));
    expect(screen.getByRole("combobox", { name: "Ownership" })).toBeTruthy();
  });
});

describe("Older results", () => {
  beforeEach(() => {
    api.available = ALL_AVAILABLE;
    api.comment.mockClear();
  });

  it("offers to re-research, which sends it back with a refresh comment", async () => {
    api.account = detail({ has_full_evidence: false });
    render(
      <MemoryRouter>
        <TooltipProvider>
          <AccountAccordion accountId="a" onAction={vi.fn()} />
        </TooltipProvider>
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole("button", { name: /Re-research for full evidence/ }));
    await waitFor(() => expect(api.comment).toHaveBeenCalledWith({ ids: ["a"], text: "refresh evidence" }));
  });

  it("doesn't offer it once the evidence is there, or on a test row", () => {
    api.account = detail({ has_full_evidence: true });
    const first = render(
      <MemoryRouter>
        <TooltipProvider>
          <AccountAccordion accountId="a" onAction={vi.fn()} />
        </TooltipProvider>
      </MemoryRouter>,
    );
    expect(screen.queryByRole("button", { name: /Re-research/ })).toBeNull();
    first.unmount();
    api.account = detail({ has_full_evidence: false, is_test: true });
    render(
      <MemoryRouter>
        <TooltipProvider>
          <AccountAccordion accountId="a" onAction={vi.fn()} />
        </TooltipProvider>
      </MemoryRouter>,
    );
    expect(screen.queryByRole("button", { name: /Re-research/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });
});
