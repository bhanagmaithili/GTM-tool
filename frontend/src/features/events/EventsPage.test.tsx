import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import EventsPage from "./EventsPage";
import { Stepper } from "./Stepper";
import { TAB_SLOTS } from "./tabSlots";

const api = vi.hoisted(() => ({ data: null as unknown }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("@/shared/api/generated/events/events", () => ({ useListCrmEvents: () => ({ data: api.data, isLoading: false, error: null }), createCrmEvent: vi.fn(), getListCrmEventsQueryKey: () => ["events"] }));

const row = (fields: object) => ({ id: "e1", name: "Example Summit", location: "London", city: "London", date_start: "2026-12-01", type: "tradeshow", status: "Quoted", currency: "USD", expected_cost_cents: 3350000, organiser: "Example Organiser", beacon_attending: true, beacon_people: [], ...fields });

describe("Events page", () => {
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

describe("event stepper and tab slots", () => {
  it("marks the current stage", () => {
    render(<Stepper stages={["Proposed", "Qualified", "Quoted"]} current="Qualified" />);
    expect(screen.getByText("Qualified")).toHaveAttribute("aria-current", "step");
    expect(screen.getByText("Proposed")).not.toHaveAttribute("aria-current");
  });

  it("keeps the unbuilt tabs as slots that say what is coming; accounts, logistics and leads are mounted", () => {
    expect(Object.keys(TAB_SLOTS)).toEqual(["accounts", "logistics", "leads", "results"]);
    expect(TAB_SLOTS.accounts.label).toBe("Accounts");
    expect(TAB_SLOTS.logistics.label).toBe("Logistics");
    expect(TAB_SLOTS.leads.label).toBe("Leads");
    render(<>{TAB_SLOTS.results.render("e1")}</>);
    expect(screen.getByText("Not built yet")).toBeInTheDocument();
  });
});
