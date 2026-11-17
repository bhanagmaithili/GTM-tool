import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FitPanel, personaText, topAccounts } from "./FitPanel";
import { FitSection } from "./FitSection";

const api = vi.hoisted(() => ({ slots: [] as { slot: string; ready: boolean }[], fit: {} as unknown, research: { event_id: "e1", exists: false, running: false } as unknown, can: ["manage_sourcing"], error: false }));
vi.mock("@/shared/api/generated/events/events", () => ({ useGetEventSlotStatus: () => ({ data: api.slots, isError: false }), useGetEventFitResearch: () => ({ data: api.research, isError: false }), getGetEventFitResearchQueryKey: (id: string) => ["fit-research", id], runEventFitCheck: vi.fn() }));
vi.mock("@/shared/api/generated/event-accounts/event-accounts", () => ({ getGetEventFitQueryKey: (id: string) => ["fit", id], scoreEventFit: vi.fn(), useGetEventFit: () => ({ data: api.fit, isError: api.error }) }));
vi.mock("@/shared/session/me", () => ({ useCan: (capability: string) => api.can.includes(capability), useMe: () => ({ data: null }) }));

const ID = (n: number) => `00000000-0000-4000-8000-00000000000${n}`;
const stored = () => ({
  event_id: "e1",
  scored: true,
  scored_at: "2026-12-01T10:30:00Z",
  running: false,
  summary: { icp_accounts: 41, right_persona: 17, in_crm: 9, by_motion: { M1: 25, M2: 12, M3: 4 }, avg_fit: 0.62 },
  accounts: [
    { company_id: ID(1), name: "Northwind Bank", motion: "M2", fit: "C", persona_match: "false", reason: "Too small for the booth cost." },
    { company_id: ID(2), name: "Contoso Systems with a very long account name that has to wrap at phone width", motion: "M1", fit: "A", persona_match: true, reason: "VP Services is on the speaker list." },
    { company_id: ID(3), name: "Fabrikam", motion: "M1", fit: "A", persona_match: "false", reason: "Right size, no named buyer yet." },
    { company_id: ID(4), name: "Adventure Works", motion: "M3", fit: "B", persona_match: "champion", reason: "SI partner with three joint clients." },
    { company_id: ID(5), name: "Litware", motion: "M1", fit: "B", persona_match: true },
    { company_id: ID(6), name: "Tailspin", motion: "M2", fit: "C", persona_match: false },
    { company_id: ID(7), name: null, motion: "M9", fit: "", persona_match: null },
  ],
  recommendation: "Send two AEs. Book meetings with the grade A accounts before the event.",
  slot_ready: true,
});
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);

beforeEach(() => { api.slots = [{ slot: "events.fit_research", ready: true }]; api.research = { event_id: "e1", exists: false, running: false }; api.fit = stored(); api.can = ["manage_sourcing"]; api.error = false; });
afterEach(cleanup);

describe("the fit panel", () => {
  it("shows the headline figures, accounts by fit grade and by motion, and the recommendation", () => {
    wrap(<FitPanel fit={stored() as never} />);
    expect(screen.getByText("41")).toBeInTheDocument();
    expect(screen.getByText("Accounts that match our profile")).toBeInTheDocument();
    expect(screen.getByText("With the right person going")).toBeInTheDocument();
    expect(screen.getByText("Already in the CRM")).toBeInTheDocument();
    const grades = screen.getByRole("list", { name: "By fit grade" });
    expect(within(grades).getByText("Fit A: 2")).toBeInTheDocument();
    expect(within(grades).getByText("Fit B: 2")).toBeInTheDocument();
    expect(within(grades).getByText("Fit C: 2")).toBeInTheDocument();
    expect(within(grades).getByText("Not rated: 1")).toBeInTheDocument();
    const motions = screen.getByRole("list", { name: "By motion" });
    expect(within(motions).getByText("M1 Enterprise: 25")).toBeInTheDocument(); // the agent's own counts, not just the ones listed below
    expect(within(motions).getByText("M3 SI partners: 4")).toBeInTheDocument();
    expect(screen.getByTestId("fit-recommendation")).toHaveTextContent("Send two AEs.");
  });

  it("lists the top five accounts, grade A first and the right person going first, then shows all on request", () => {
    wrap(<FitPanel fit={stored() as never} />);
    const top = within(screen.getByRole("list", { name: "Top accounts" })).getAllByRole("listitem");
    expect(top).toHaveLength(5);
    expect(top[0]).toHaveTextContent(/Contoso Systems/);
    expect(top[0]).toHaveTextContent("Right person going");
    expect(top[1]).toHaveTextContent("Fabrikam");
    expect(top[1]).toHaveTextContent("Right person not confirmed");
    expect(top[2]).toHaveTextContent("Adventure Works"); // grade B, a persona named; ties keep the agent's order
    expect(top[2]).toHaveTextContent("Persona: Champion");
    expect(top[3]).toHaveTextContent("Litware");
    expect(screen.getByRole("link", { name: /Contoso Systems/ })).toHaveAttribute("href", `/accounts/${ID(2)}`);
    fireEvent.click(screen.getByRole("button", { name: "Show all 7" }));
    expect(within(screen.getByRole("list", { name: "Top accounts" })).getAllByRole("listitem")).toHaveLength(7);
    expect(screen.getByText("Account 00000000")).toBeInTheDocument(); // no name stored: never a blank row
  });

  it("keeps long names breakable and never prints raw JSON", () => {
    const { container } = wrap(<FitPanel fit={stored() as never} />);
    expect(container.textContent).not.toMatch(/[{}"]/);
    expect(screen.getByRole("link", { name: /Contoso Systems/ })).toHaveClass("break-words", "min-w-0");
    fireEvent.click(screen.getByText("More figures"));
    expect(container.textContent).toContain("Avg fit: 0.62");
  });

  it("falls back to counting the accounts when the summary names no motions", () => {
    const fit = { ...stored(), summary: { icp_accounts: 2 } };
    wrap(<FitPanel fit={fit as never} />);
    expect(within(screen.getByRole("list", { name: "By motion" })).getByText("M1 Enterprise: 3")).toBeInTheDocument();
  });

  it("shows the figures straight away when the agent's summary has none the panel reads by name", () => {
    wrap(<FitPanel fit={{ event_id: "e1", scored: true, summary: { accounts: 120 }, accounts: [] } as never} />);
    expect(screen.getByText("Accounts:")).toBeVisible();
  });

  it("orders accounts and words the persona answer", () => {
    expect(topAccounts([{ fit: "C" }, { fit: "A", persona_match: false }, { fit: "A", persona_match: true }]).map((r) => `${r.fit}${r.persona_match}`)).toEqual(["Atrue", "Afalse", "Cundefined"]);
    expect([personaText("true"), personaText(false), personaText("buyer"), personaText("")]).toEqual(["Right person going", "Right person not confirmed", "Persona: Buyer", null]);
  });
});

const researched = () => ({
  event_id: "e1", exists: true, running: false, slot_ready: true, verdict: "go_small", why: "Two named buyers at ICP accounts, but a high cost per meeting.", confidence: "medium",
  gates: [{ key: "icp_with_persona", label: "ICP accounts with the right persona", value: 7 }, { key: "cost_per_meeting", label: "Cost per expected meeting", value: 1500, note: "limit not set" }],
  evidence_mix: { named_person: 3, company_only: 9 },
  companies: [
    { name: "Acme", domain: "acme.com", role: "sponsor", edition: 2025, evidence: "named_person", titles: ["VP Services"], source_url: "https://example.com/a", icp_verdict: "M1", persona_match: "yes", in_crm: true, reason: "Sponsor with two services leaders.", crm_status: "customer" },
    { name: "Globex", domain: "globex.com", role: "attendee_company", edition: 2025, evidence: "company_only", titles: [], icp_verdict: "not_fit", in_crm: false, crm_status: "none" },
  ],
  sources: [{ url: "https://example.com/agenda", title: "2025 agenda" }], scored_at: "2026-11-17T10:00:00Z", source: "run",
});

describe("the fit section's states", () => {
  it("offers Run fit check and the empty state when nothing has run, with the old button gone", () => {
    api.fit = { event_id: "e1", scored: false, running: false, summary: {}, accounts: [] };
    wrap(<FitSection eventId="e1" />);
    expect(screen.getByRole("button", { name: "Run fit check" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: /fit score/ })).toBeNull();
    expect(screen.getByTestId("fit-empty")).toHaveTextContent("No fit summary yet");
  });

  it("shows the research verdict, why, gates, evidence mix and Re-run once there is a result", () => {
    api.research = researched();
    wrap(<FitSection eventId="e1" />);
    expect(screen.getByRole("button", { name: "Re-run" })).toBeEnabled();
    expect(screen.getByText("Go small")).toBeInTheDocument();
    expect(screen.getByText(/high cost per meeting/)).toBeInTheDocument();
    expect(screen.getByText("Cost per expected meeting")).toBeInTheDocument();
    expect(screen.getByText(/1,500, limit not set/)).toBeInTheDocument();
    expect(screen.getByText("Named person: 3")).toBeInTheDocument();
    expect(screen.getByText("Medium confidence")).toBeInTheDocument();
  });

  it("says No usable result for an empty answer with no reason: no Skip, no gates, no verdict, and Re-run stays", () => {
    api.research = { event_id: "e1", exists: true, usable: false, running: false, slot_ready: true, scored_at: "2026-11-17T10:00:00Z" };
    wrap(<FitSection eventId="e1" />);
    expect(screen.getByTestId("fit-no-result")).toHaveTextContent("No usable result");
    expect(screen.queryByText("Skip")).toBeNull();
    expect(screen.queryByText("Gates")).toBeNull();
    expect(screen.getByRole("button", { name: "Re-run" })).toBeEnabled();
  });

  it("filters the company list by evidence, ICP verdict and CRM status and links the sources", () => {
    api.research = researched();
    wrap(<FitSection eventId="e1" />);
    const list = screen.getByTestId("fit-research-companies");
    expect(within(list).getByText("Companies (2 of 2)")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Filter by evidence"), { target: { value: "named_person" } });
    expect(within(list).getByText("Companies (1 of 2)")).toBeInTheDocument();
    expect(within(list).getByText("Acme")).toBeInTheDocument();
    expect(within(list).queryByText("Globex")).toBeNull();
    fireEvent.change(screen.getByLabelText("Filter by CRM status"), { target: { value: "none" } });
    expect(within(list).getByText("No company matches these filters.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "2025 agenda" })).toHaveAttribute("href", "https://example.com/agenda");
  });

  it("says not enough evidence needs a person's call, labels a partial result and shows Beacon's own commitment as a note", () => {
    api.research = { ...researched(), verdict: "not_enough_evidence", complete: false, own_commitment: "Summit partner and speaker.", audience_profile: "Mostly CS leaders." };
    wrap(<FitSection eventId="e1" />);
    expect(screen.getAllByText("Not enough evidence").length).toBeGreaterThan(0);
    expect(screen.getByTestId("fit-no-decision")).toHaveTextContent("still needs a person's call");
    expect(screen.getByText("Partial")).toBeInTheDocument();
    expect(screen.getByTestId("fit-partial")).toBeInTheDocument();
    expect(screen.getByTestId("fit-own")).toHaveTextContent("Beacon at this event: Summit partner and speaker.");
    expect(within(screen.getByTestId("fit-research-companies")).queryByText(/Beacon/)).toBeNull();
  });

  it("shows the thresholds beside the gates, the CRM's own verdict against the research's, the Tier 1 note, the conflicts and the CRM facts per company", () => {
    api.research = {
      ...researched(),
      verdict: "go_small",
      research_verdict: "go",
      gates: [
        { key: "icp_with_persona", label: "ICP accounts with the right persona", value: 9, target: 15, small_target: 8 },
        { key: "tier1_or_deal", label: "Tier 1 or active-deal accounts", value: 1, target: 3, small_target: 1, note: "Tier 1 list not loaded yet: only active and open deals are counted." },
        { key: "cost_per_meeting", label: "Cost per expected meeting", value: 1500, target: 1200 },
      ],
      conflicts: [{ domain: "acme.com", name: "Acme", kind: "target_but_set_aside", research: "M1", crm: "Marked not a fit in the CRM." }],
      competitors_present: ["Rival Co"],
      gaps: ["No speaker list for 2024."],
      issues: ["One page would not load."],
      companies: [{ name: "Acme", domain: "acme.com", evidence: "named_person", icp_verdict: "M1", in_crm: true, crm_status: "active_deal", crm_tier1: true, crm_deal_stage: "demo_done", crm_deal_owner: "Dana", crm_not_a_fit: true, crm_recotap_tier: "hot", crm_recotap_score: 80, logo_wall: false, titles: [] }],
    };
    wrap(<FitSection eventId="e1" />);
    expect(screen.getByText(/Go needs 15, Go small 8/)).toBeInTheDocument();
    expect(screen.getByText(/Tier 1 list not loaded yet/)).toBeInTheDocument();
    expect(screen.getByText(/Go needs 1,200/)).toBeInTheDocument();
    expect(screen.getByTestId("fit-research-said")).toHaveTextContent("The research agent said Go");
    expect(within(screen.getByTestId("fit-conflicts")).getByText(/Target in the research, set aside in the CRM: Marked not a fit/)).toBeInTheDocument();
    expect(screen.getByText("Rival Co")).toBeInTheDocument();
    expect(screen.getByText("No speaker list for 2024.")).toBeInTheDocument();
    expect(screen.getByTestId("fit-company-crm")).toHaveTextContent("Tier 1 · Deal: Demo done (Dana) · Not a fit · Recotap hot 80");
  });

  it("hides the retired earlier fit score entirely (its skip would contradict the new summary) and disables the button while a check runs", () => {
    api.research = { ...researched(), running: true };
    wrap(<FitSection eventId="e1" />);
    expect(screen.queryByTestId("fit-earlier")).toBeNull();
    expect(screen.queryByTestId("fit-panel")).toBeNull();
    expect(screen.queryByText(/Earlier fit score/)).toBeNull();
    expect(screen.getByRole("button", { name: "Re-run" })).toBeDisabled();
    expect(screen.getByTestId("fit-progress")).toHaveTextContent("research agent");
  });

  it("with the agent not set up, disables the button saying so", () => {
    api.fit = { event_id: "e1", scored: false, running: false, summary: {}, accounts: [], slot_ready: false };
    api.slots = [{ slot: "events.fit_research", ready: false }];
    wrap(<FitSection eventId="e1" />);
    expect(screen.getByTestId("fit-empty")).toHaveTextContent("The agent is not set up yet");
    expect(screen.getByRole("button", { name: "Run fit check" })).toBeDisabled();
    expect(screen.getAllByText("Agent not set up").length).toBeGreaterThan(0);
  });

  it("shows people who cannot run it the empty state with no button", () => {
    api.can = [];
    api.fit = { event_id: "e1", scored: false, running: false, summary: {}, accounts: [] };
    wrap(<FitSection eventId="e1" />);
    expect(screen.queryByRole("button", { name: /fit check|Re-run/ })).toBeNull();
    expect(screen.getByTestId("fit-empty")).toHaveTextContent("Someone who manages sourcing runs it.");
  });

  it("shows a failed check's reason", () => {
    api.research = { event_id: "e1", exists: false, running: false, run_status: "failed", run_error: "Agent timed out" };
    wrap(<FitSection eventId="e1" />);
    expect(screen.getByRole("alert")).toHaveTextContent("The last fit check failed: Agent timed out");
  });
});
