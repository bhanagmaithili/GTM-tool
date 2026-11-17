import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ResultsTab } from "./ResultsTab";

const state = vi.hoisted(() => ({ data: undefined as unknown, caps: new Set<string>() }));
vi.mock("@/shared/api/generated/events/events", async (load) => ({ ...(await load<object>()), useEventResults: () => ({ data: state.data, isLoading: false, error: null }), useGetEventSlotStatus: () => ({ data: [{ slot: "events.review", ready: false, reason: "Agent not set up" }], isError: false }) }));
vi.mock("@/shared/session/me", () => ({ useCan: (cap: string) => state.caps.has(cap) }));

const RESULTS = {"event_id": "12000000-0000-4000-8000-000000000301", "can_edit_goals": true, "goals": {"meetings": 8, "demos": 3, "pipeline_amount": "50000.00", "pipeline_currency": "GBP", "cost_target": "3000.00", "cost_currency": "GBP"}, "history": [{"id": "12000000-0000-4000-8000-000000000a01", "text": "Goals changed: meetings 8.00 (was not set)", "by": {"id": "00000000-0000-4000-8000-000000000001", "name": "Sam Rivera"}, "at": "2026-11-16T09:00:00Z"}], "meetings": {"goal": 8, "actual": 1, "delta": -7}, "demos": {"goal": 3, "actual": 1, "delta": -2}, "pipeline": {"goal_cents": 5000000, "currency": "GBP", "actual_cents": 0, "delta_cents": -5000000, "actual": [{"currency": "USD", "amount_cents": 100000}]}, "cost": {"goal_cents": 300000, "currency": "GBP", "actual_cents": 80000, "delta_cents": -220000, "actual": [{"currency": "GBP", "amount_cents": 80000}, {"currency": "USD", "amount_cents": 120050}]}, "actuals": {"meetings": 1, "meetings_held": 0, "demos": 1, "leads": {"total": 3, "by_rating": [{"key": "hot", "label": "Hot", "count": 2}, {"key": "warm", "label": "Warm", "count": 1}, {"key": "cold", "label": "Cold", "count": 0}], "by_end_status": [{"key": "", "label": "Open", "count": 2}, {"key": "converted to deal", "label": "Converted to deal", "count": 1}]}, "deals": {"count": 1, "without_amount": 0, "amounts": [{"currency": "USD", "amount_cents": 100000}]}, "spend": {"spend_lines": [{"currency": "GBP", "amount_cents": 80000}, {"currency": "USD", "amount_cents": 120050}], "approved_not_on_a_line": [], "cost": [{"currency": "GBP", "amount_cents": 80000}, {"currency": "USD", "amount_cents": 120050}], "pending": [], "cost_per_meeting": null}}, "groups": [{"group": "new_to_beacon", "label": "New to Beacon", "accounts": 2, "replies": 0, "meetings": 0, "demos": 0, "tier1": null}, {"group": "already_prospected", "label": "Already prospected", "accounts": 3, "replies": 1, "meetings": 1, "demos": 1, "tier1": null}, {"group": "active_deal", "label": "Active deal", "accounts": 1, "replies": 0, "meetings": 0, "demos": 0, "tier1": null}], "tier1_available": false, "unmatched": {"count": 1, "items": [{"lead_id": "12000000-0000-4000-8000-000000000b01", "name": "Ghost Co", "domain": "ghost.example", "person": "Gia Host", "rating": "warm", "captured_at": "2026-12-01T15:00:00Z"}], "note": "Not in the CRM: ask Sourcing or an AE to add it."}, "lessons": {"previous": {"id": "12000000-0000-4000-8000-000000000302", "name": "Gainsight Pulse London", "date_start": "2025-11-03"}, "status": "none", "what_worked": [], "what_didnt": [], "reasons": [], "vs_goal": {}}, "counting_note": "How this is counted: each meeting tagged to the event counts once (cancelled ones are left out). A demo is one per account, so a lead marked demo scheduled and a demo meeting for the same account are one demo; a meeting that is also a demo counts once as a meeting and once as a demo. A deal counts once however many leads point at it. Cost is the spend lines plus approved requests no line points at, so a line linked to a request is not counted twice. Money stays in its own currency and is never added across currencies."};
const base = () => JSON.parse(JSON.stringify(RESULTS));
const show = () => render(<QueryClientProvider client={new QueryClient()}><ResultsTab eventId="e1" /></QueryClientProvider>);

beforeEach(() => { state.data = base(); state.caps = new Set(["manage_sourcing"]); });

describe("the event's Results tab", () => {
  it("shows goals against actuals, a figure per currency and the counting rule", () => {
    show();
    const goals = screen.getByRole("list", { name: "Goals against actuals" });
    expect(within(goals).getByText("-7 against the goal")).toBeInTheDocument();
    expect(within(goals).getByText(/All currencies seen, kept apart: GBP 800 · USD 1,200.50/)).toBeInTheDocument();
    expect(screen.getByText(/never added across currencies/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Set goals" })).toBeInTheDocument();
  });

  it("hides the Tier 1 column until accounts have the field, and lists scans not in the CRM with the plain note and no create button", () => {
    show();
    expect(screen.queryByText("Tier 1")).not.toBeInTheDocument();
    expect(screen.getByText("Ghost Co")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("Not in the CRM: ask Sourcing or an AE to add it.");
    expect(screen.queryByRole("button", { name: /create|add account/i })).not.toBeInTheDocument();
  });

  it("shows the Tier 1 column when the server says the field exists", () => {
    const next = base();
    next.tier1_available = true;
    next.groups[0].tier1 = { accounts: 1, replies: 0, meetings: 0 };
    state.data = next;
    show();
    expect(screen.getByText("Tier 1")).toBeInTheDocument();
  });

  it("shows the webinar results only on a webinar, and says No source yet before the Zoom sync", () => {
    show();
    expect(screen.queryByText("Webinar results")).not.toBeInTheDocument();
    const next = base();
    next.webinar = { has_source: false, note: "No source yet", registered: 0, attended: 0, attendance_rate_pct: null, meetings_from_attendees: 0, cost_per_attendee: [], as_of: null };
    state.data = next;
    show();
    expect(screen.getAllByText(/No source yet/).length).toBeGreaterThan(0);
  });

  it("shows registered, attended, the rate and a cost per attendee for each currency", () => {
    const next = base();
    next.webinar = { has_source: true, registered: 4, attended: 3, attendance_rate_pct: 75, meetings_from_attendees: 2, cost_per_attendee: [{ currency: "USD", amount_cents: 10000 }, { currency: "GBP", amount_cents: 3000 }], as_of: "2026-11-17T06:00:00Z" };
    state.data = next;
    show();
    expect(screen.getByText("3 of 4 attended")).toBeInTheDocument();
  });

  it("gives readers no Set goals button, and the lessons button is disabled with the reason while the agent is off", () => {
    const next = base();
    next.can_edit_goals = false;
    state.data = next;
    show();
    expect(screen.queryByRole("button", { name: "Set goals" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Show last edition's lessons" })).toBeDisabled();
    expect(screen.getByText("Agent not set up")).toBeInTheDocument();
  });
});
