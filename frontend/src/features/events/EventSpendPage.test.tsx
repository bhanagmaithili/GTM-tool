import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import EventSpendPage from "./EventSpendPage";

const state = vi.hoisted(() => ({
  data: null as unknown,
  loading: false,
  error: false,
  me: { role: "marketing", capabilities: ["manage_events"] } as { role: string; capabilities: string[] },
  role: "marketing",
  params: vi.fn(),
}));
vi.mock("@/shared/api/generated/events/events", () => ({
  useEventSpend: (params: unknown) => (state.params(params), { data: state.data, isLoading: state.loading, error: state.error ? new Error("x") : null }),
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: state.me }) }));
vi.mock("@/shared/session/auth", () => ({ useAuth: () => ({ user: { role: state.role } }) }));

const cats = (fields: Record<string, { currency: string; amount_cents: number }[]> = {}) => ["travel", "booth", "goodies", "shipping", "other"].map((category) => ({ category, amounts: fields[category] ?? [] }));
const event = (fields: object = {}) => ({ id: "e1", name: "US Summit", status: "Proposed", edition_year: 2026, date_start: "2026-12-01", date_end: null, expected_cost: [{ currency: "USD", amount_cents: 1000000 }], logistics: cats({ travel: [{ currency: "USD", amount_cents: 41250 }], booth: [{ currency: "GBP", amount_cents: 122810 }] }), approved: [{ currency: "USD", amount_cents: 200000 }], pending: [], spend_lines: [{ currency: "GBP", amount_cents: 80000 }, { currency: "USD", amount_cents: 120050 }], ...fields });
const body = () => ({
  events: [event(), event({ id: "e2", name: "UK Summit", expected_cost: [{ currency: "GBP", amount_cents: 500000 }], logistics: cats(), approved: [], pending: [{ currency: "GBP", amount_cents: 70000 }], spend_lines: [] })],
  totals: { expected_cost: [{ currency: "GBP", amount_cents: 500000 }, { currency: "USD", amount_cents: 1000000 }], logistics: cats({ travel: [{ currency: "USD", amount_cents: 41250 }] }), approved: [{ currency: "USD", amount_cents: 200000 }], pending: [{ currency: "GBP", amount_cents: 70000 }], spend_lines: [{ currency: "GBP", amount_cents: 80000 }, { currency: "USD", amount_cents: 120050 }] },
  currencies: ["GBP", "USD"], years: [2026, 2025],
});
const open = () => render(<MemoryRouter><EventSpendPage /></MemoryRouter>);

beforeEach(() => {
  state.data = body();
  state.loading = false;
  state.error = false;
  state.me = { role: "marketing", capabilities: ["manage_events"] };
  state.role = "marketing";
  state.params.mockReset();
});

describe("the Event spend page", () => {
  it("shows each amount in its own currency and a totals row with one line per currency", () => {
    open();
    const totals = screen.getByText(/Total per currency/).closest("tr")!;
    expect(within(totals).getByText("£5,000")).toBeInTheDocument();
    expect(within(totals).getByText("$10,000")).toBeInTheDocument();
    expect(within(totals).getByText(/GBP, USD: kept apart, never converted/)).toBeInTheDocument();
    expect(screen.getByText("£1,228.10")).toBeInTheDocument(); // cents are not rounded away
    expect(screen.getAllByText("Booth").length).toBeGreaterThan(0);
  });

  it("keeps approved and pending apart and shows no paid figure", () => {
    open();
    expect(screen.getByRole("columnheader", { name: "Approved requests" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Pending approval" })).toBeInTheDocument();
    expect(screen.queryByText(/paid/i, { selector: "th, td" })).toBeNull();
  });

  it("shows the spend lines entered on each event as one line per currency, apart from approved spend", () => {
    open();
    expect(screen.getByRole("columnheader", { name: "Spend lines entered" })).toBeInTheDocument();
    const totals = screen.getByText(/Total per currency/).closest("tr")!;
    expect(within(totals).getByText("£800")).toBeInTheDocument();
    expect(within(totals).getByText("$1,200.50")).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Approved requests" })).toBeInTheDocument(); // the labels stay as they were
  });

  it("links each event to its page for a role that can open events, and not for Finance", () => {
    const { unmount } = open();
    expect(screen.getByRole("link", { name: "US Summit" })).toHaveAttribute("href", "/events/e1");
    unmount();
    state.role = "finance";
    state.me = { role: "finance", capabilities: ["view_event_finance"] };
    open();
    expect(screen.getByText("US Summit")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "US Summit" })).toBeNull();
  });

  it("sends a role without the capability away", () => {
    state.me = { role: "ae", capabilities: [] };
    open();
    expect(screen.queryByText("Event spend")).toBeNull();
  });

  it("passes the year and stage filters to the request", () => {
    open();
    fireEvent.change(screen.getByLabelText("Year"), { target: { value: "2025" } });
    expect(state.params).toHaveBeenLastCalledWith({ year: 2025 });
    fireEvent.change(screen.getByLabelText("Stage"), { target: { value: "Done" } });
    expect(state.params).toHaveBeenLastCalledWith({ year: 2025, status: "Done" });
  });

  it("shows an empty state, a skeleton while loading, and an error state", () => {
    state.data = { events: [], totals: { expected_cost: [], logistics: cats(), approved: [], pending: [] }, currencies: [], years: [] };
    const first = open();
    expect(screen.getByText("No events to show")).toBeInTheDocument();
    first.unmount();
    state.loading = true;
    state.data = null;
    const second = open();
    expect(screen.queryByText("No events to show")).toBeNull();
    second.unmount();
    state.loading = false;
    state.error = true;
    open();
    expect(screen.getByText("Event spend didn't load")).toBeInTheDocument();
  });

  it("shows dashes for an event with nothing in a column", () => {
    state.data = { ...body(), events: [event({ id: "e3", name: "Quiet", expected_cost: [], logistics: cats(), approved: [], pending: [] })] };
    open();
    const row = screen.getByText("Quiet").closest("tr")!;
    expect(within(row).getAllByText("—")).toHaveLength(4);
  });
});
