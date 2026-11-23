import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import EventDetailPage from "./EventDetailPage";
import EventsPage from "./EventsPage";

const api = vi.hoisted(() => ({ can: ["manage_event_logistics"] as string[], add: vi.fn(), change: vi.fn(), stock: [] as unknown[], queryOptions: undefined as unknown }));
vi.mock("@/shared/api/generated/events/events", async (load) => ({
  ...(await load<object>()),
  useListCrmEvents: () => ({ data: { can_edit: false, items: [{ id: "e1", name: "Example Summit", type: "tradeshow", status: "Quoted", currency: "USD", date_start: "2026-12-01" }] }, isLoading: false, error: null, refetch: vi.fn() }),
  useEventDetail: () => ({ data: null, isLoading: true, error: null }),
}));
vi.mock("@/shared/api/generated/event-logistics/event-logistics", () => ({
  useEventGoodsListGoodiesInventory: (options: unknown) => { api.queryOptions = options; return { data: api.stock, isLoading: false }; },
  getEventGoodsListGoodiesInventoryQueryKey: () => ["stock"],
  eventGoodsAddGoodiesItem: (...a: unknown[]) => api.add(...a),
  eventGoodsChangeGoodiesItem: (...a: unknown[]) => api.change(...a),
  eventGoodsListGoodiesInventory: vi.fn(),
}));
vi.mock("@/shared/session/me", () => ({ useCan: (c: string) => api.can.includes(c), useMe: () => ({ data: null, isLoading: false }) }));

const stock = [{ id: "i1", item: "Notebook", kind: "swag", quantity: 10, location: "sf_office", condition: "good", reusable: false, allocated_to_upcoming: 12 }];
const Where = () => <p data-testid="where">{useLocation().pathname + useLocation().search}</p>;
const open = (path: string, element = <EventsPage />) => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={[path]}><Where /><Routes><Route path="/events" element={element} /><Route path="/events/:id" element={<EventDetailPage />} /></Routes></MemoryRouter></QueryClientProvider>);

beforeEach(() => { api.can = ["manage_event_logistics"]; api.stock = stock; api.add.mockReset().mockResolvedValue([]); window.localStorage.clear(); });
afterEach(cleanup);

describe("The Events page has a Setup tab with the goodies inventory", () => {
  it("opens on the events, and Setup shows the inventory instead of the list", () => {
    open("/events");
    expect(screen.getByRole("tab", { name: "Events", selected: true })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Example Summit" })).toBeTruthy();
    expect(screen.queryByText("Notebook")).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Setup" }));
    expect(screen.getByTestId("where").textContent).toBe("/events?tab=setup");
    expect(screen.getByRole("tab", { name: "Setup", selected: true })).toBeTruthy();
    expect(screen.getByText("Notebook")).toBeTruthy();
    expect(screen.getByText("Short by 2")).toBeTruthy();  // what the upcoming events take is counted against the stock
    expect(screen.queryByRole("link", { name: "Example Summit" })).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Events" }));
    expect(screen.getByTestId("where").textContent).toBe("/events");
    expect(screen.getByRole("link", { name: "Example Summit" })).toBeTruthy();
  });

  it("is linkable, and the stock is entered here once", async () => {
    open("/events?tab=setup");
    expect(screen.getByText(/Enter what we own once, here/)).toBeTruthy();
    expect((api.queryOptions as { query: { refetchOnMount: string } }).query.refetchOnMount).toBe("always");  // what events took since is shown fresh
    fireEvent.change(screen.getByLabelText("Item"), { target: { value: "Pens" } });
    fireEvent.change(screen.getByLabelText("Quantity"), { target: { value: "50" } });
    fireEvent.click(screen.getByRole("button", { name: "Add to inventory" }));
    await waitFor(() => expect(api.add).toHaveBeenCalledWith({ item: "Pens", quantity: 50, location: "sf_office" }));
  });

  it("is read-only for a person who cannot run event logistics", () => {
    api.can = [];
    open("/events?tab=setup");
    expect(screen.getByText("Notebook")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Add to inventory" })).toBeNull();
    expect(screen.queryByLabelText("Notebook quantity")).toBeNull();
  });
});

describe("Old links to the inventory still land on it", () => {
  it.each(["/events/e1?tab=logistics#logistics-inventory", "/events/e1?tab=inventory"])("%s goes to the Setup tab", (path) => {
    open(path);
    expect(screen.getByTestId("where").textContent).toBe("/events?tab=setup");
    expect(screen.getByText("Notebook")).toBeTruthy();
  });
});
