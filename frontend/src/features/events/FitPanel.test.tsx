import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FitPanel, personaText, topAccounts } from "./FitPanel";
import { FitSection } from "./FitSection";

const api = vi.hoisted(() => ({ slots: [] as { slot: string; ready: boolean }[], fit: {} as unknown, can: ["manage_sourcing"], error: false }));
vi.mock("@/shared/api/generated/events/events", () => ({ useGetEventSlotStatus: () => ({ data: api.slots, isError: false }) }));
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

beforeEach(() => { api.slots = [{ slot: "events.fit_score", ready: true }]; api.fit = stored(); api.can = ["manage_sourcing"]; api.error = false; });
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

describe("the fit section's states", () => {
  it("shows the panel and a Re-run button once scored", () => {
    wrap(<FitSection eventId="e1" />);
    expect(screen.getByTestId("fit-panel")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Re-run fit score" })).toBeEnabled();
  });

  it("says Scoring part 3 of 6 with a bar while it runs, and still shows what has landed", () => {
    api.fit = { ...stored(), running: true, parts_done: 2, parts_total: 6 };
    wrap(<FitSection eventId="e1" />);
    expect(screen.getByRole("status")).toHaveTextContent("Scoring part 3 of 6");
    expect(screen.getByTestId("fit-panel")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Re-run fit score" })).toBeDisabled();
  });

  it("explains the empty state and, with the agent not set up, disables the button saying so", () => {
    api.fit = { event_id: "e1", scored: false, running: false, summary: {}, accounts: [], slot_ready: false };
    api.slots = [{ slot: "events.fit_score", ready: false }];
    wrap(<FitSection eventId="e1" />);
    expect(screen.getByTestId("fit-empty")).toHaveTextContent("No fit summary yet");
    expect(screen.getByTestId("fit-empty")).toHaveTextContent("The agent is not set up yet");
    expect(screen.getByRole("button", { name: "Run fit score" })).toBeDisabled();
    expect(screen.getAllByText("Agent not set up").length).toBeGreaterThan(0);
    expect(screen.queryByTestId("fit-panel")).toBeNull();
  });

  it("shows people who cannot run it the empty state with no button", () => {
    api.can = [];
    api.fit = { event_id: "e1", scored: false, running: false, summary: {}, accounts: [] };
    wrap(<FitSection eventId="e1" />);
    expect(screen.queryByRole("button", { name: /fit score/ })).toBeNull();
    expect(screen.getByTestId("fit-empty")).toHaveTextContent("Someone who manages sourcing runs it.");
  });

  it("shows a failed run's reason, and that the summary is from the part that finished", () => {
    api.fit = { ...stored(), run_status: "failed", run_error: "Agent timed out" };
    wrap(<FitSection eventId="e1" />);
    expect(screen.getByRole("alert")).toHaveTextContent("The last scoring run failed: Agent timed out The summary below is from the part that finished.");
  });
});
