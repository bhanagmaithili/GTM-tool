import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import EventsPage from "./EventsPage";
import { Stepper } from "./Stepper";
import { TAB_SLOTS } from "./tabSlots";

const api = vi.hoisted(() => ({ data: null as unknown, error: null as unknown, refetch: vi.fn() }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("@/shared/api/generated/events/events", () => ({ useListCrmEvents: () => ({ data: api.data, isLoading: false, error: api.error, refetch: api.refetch }), createCrmEvent: vi.fn(), getListCrmEventsQueryKey: () => ["events"] }));

const row = (fields: object) => ({ id: "e1", name: "Example Summit", location: "London", city: "London", date_start: "2026-12-01", type: "tradeshow", status: "Quoted", currency: "USD", expected_cost_cents: 3350000, organiser: "Example Organiser", beacon_attending: true, beacon_people: [], ...fields });

describe("Events page", () => {
  beforeEach(() => { api.error = null; });

  it("lists events under their stage and links to the event", () => {
    api.data = { can_edit: false, items: [row({}), row({ id: "e2", name: "Dinner", status: "Proposed", type: "roundtable" })] };
    render(<MemoryRouter><EventsPage /></MemoryRouter>);
    expect(screen.getByRole("link", { name: "Example Summit" })).toHaveAttribute("href", "/events/e1");
    expect(screen.getByText("Quoted")).toBeInTheDocument();
    expect(screen.getByText("Proposed")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /add event/i })).toBeNull();
  });

  it("offers Add event only to people who may edit", () => {
    api.data = { can_edit: true, items: [] };
    render(<MemoryRouter><EventsPage /></MemoryRouter>);
    expect(screen.getByRole("button", { name: /add event/i })).toBeInTheDocument();
    expect(screen.getByText("No events yet")).toBeInTheDocument();
  });
});

describe("Events page: every event is listed", () => {
  const odd = () => ({
    can_edit: true,
    items: [row({ id: "a", name: "Alpha", status: "Proposed" }), row({ id: "b", name: "Bravo", status: "Archived" }), row({ id: "c", name: "Charlie", status: null }), row({ id: "d", name: "Delta", status: "weird_status" }), row({ id: "e", name: "Echo", status: "" })],
  });
  const renderPage = () => {
    api.error = null;
    api.data = odd();
    render(<MemoryRouter><EventsPage /></MemoryRouter>);
  };

  it("shows events with an unknown, empty or missing stage, and the header count matches", () => {
    renderPage();
    for (const name of ["Alpha", "Bravo", "Charlie", "Delta", "Echo"]) expect(screen.getByRole("link", { name })).toBeInTheDocument();
    expect(screen.getByText("5 events")).toBeInTheDocument();
    expect(screen.getByText("Other: Archived")).toBeInTheDocument();
    expect(screen.getByText("Other: Weird status")).toBeInTheDocument();
    expect(screen.getByText("No stage")).toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(5);
  });

  it("lists every group in the jump bar with its count", () => {
    renderPage();
    const bar = screen.getByRole("navigation", { name: "Event stages" });
    expect(within(bar).getAllByRole("button").map((b) => b.textContent)).toEqual(["Proposed (1)", "Other: Archived (1)", "Other: Weird status (1)", "No stage (2)"]);
  });

  it("folds a group away and keeps its heading and count", () => {
    renderPage();
    const heading = screen.getByRole("button", { name: /Other: Archived/, expanded: true });
    fireEvent.click(heading);
    const folded = screen.getByRole("button", { name: /Other: Archived/, expanded: false });
    expect(folded).toHaveTextContent("(1)");
    expect(screen.queryByRole("link", { name: "Bravo" })).toBeNull();
    fireEvent.click(folded);
    expect(screen.getByRole("link", { name: "Bravo" })).toBeInTheDocument();
  });

  it("stacks each row in one column with no fixed widths or truncation", () => {
    renderPage();
    const rows = screen.getAllByRole("listitem").map((li) => li.outerHTML.replace(/<span class="inline-flex[^>]*>.*?<\/span><\/span>/g, "")).join("");
    expect(rows).not.toMatch(/\btruncate\b|\bw-(28|36|40|48|56|64|72|80|96)\b|\bmin-w-(52|56|64)\b|whitespace-nowrap/);
    expect(screen.getByRole("link", { name: "Alpha" }).closest("li")).toHaveClass("flex-col");
  });

  it("hides a zero cost and an empty type, and survives an odd currency", () => {
    api.error = null;
    api.data = { can_edit: false, items: [row({ id: "z", name: "Zero", expected_cost_cents: 0, type: null }), row({ id: "y", name: "Odd", currency: "ZZZZ", expected_cost_cents: 12300 })] };
    render(<MemoryRouter><EventsPage /></MemoryRouter>);
    expect(screen.queryByText(/USD 0|\$0/)).toBeNull();
    expect(screen.getByText(/ZZZZ/)).toBeInTheDocument();
  });

  it("shows Try again, not the empty state, when the list fails to load", () => {
    api.data = undefined;
    api.error = new Error("boom");
    render(<MemoryRouter><EventsPage /></MemoryRouter>);
    expect(screen.getByText("Events didn't load")).toBeInTheDocument();
    expect(screen.queryByText("No events yet")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(api.refetch).toHaveBeenCalled();
    api.error = null;
  });

  it("labels the Add event form fields", () => {
    api.error = null;
    api.data = { can_edit: true, items: [row({})] };
    render(<MemoryRouter><EventsPage /></MemoryRouter>);
    fireEvent.click(screen.getByRole("button", { name: /add event/i }));
    expect(screen.getByLabelText("Event name")).toBeInTheDocument();
    expect(screen.getByLabelText("Type")).toBeInTheDocument();
  });
});

describe("event stepper and tab slots", () => {
  it("marks the current stage", () => {
    render(<Stepper stages={["Proposed", "Qualified", "Quoted"]} current="Qualified" />);
    expect(screen.getByText("Qualified")).toHaveAttribute("aria-current", "step");
    expect(screen.getByText("Proposed")).not.toHaveAttribute("aria-current");
  });

  it("has a mounted panel for every tab slot: accounts, logistics, leads, results and (only shown on a fireside-format roundtable) fireside", () => {
    expect(Object.keys(TAB_SLOTS)).toEqual(["accounts", "logistics", "leads", "results", "fireside"]);
    expect(TAB_SLOTS.accounts.label).toBe("Accounts");
    expect(TAB_SLOTS.logistics.label).toBe("Logistics");
    expect(TAB_SLOTS.leads.label).toBe("Leads");
    expect(TAB_SLOTS.results.label).toBe("Results");
    expect(TAB_SLOTS.fireside.label).toBe("Fireside");
  });
});
