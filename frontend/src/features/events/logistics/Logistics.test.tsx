import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { BoothChecklist, GoodiesAndShipments, OnsiteChecks, PromotionList, TravelGrid } from ".";
import { LogisticsTab } from "./LogisticsTab";

const api = vi.hoisted(() => ({ view: null as unknown, stock: [] as unknown[], setData: vi.fn(), invalidate: vi.fn(async () => undefined), calls: {} as Record<string, ReturnType<typeof vi.fn>> }));
const fn = (name: string, result?: () => unknown): ((...a: unknown[]) => Promise<unknown>) => ((api.calls[name] ??= vi.fn(async () => (result ? result() : api.view))) as never);

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: api.setData, invalidateQueries: api.invalidate }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Ada" }] }) }));
vi.mock("@/shared/api/generated/event-logistics/event-logistics", () => ({
  useEventLogisticsReadLogistics: () => ({ data: api.view, isLoading: false }),
  getEventLogisticsReadLogisticsQueryKey: () => ["logistics"],
  useEventGoodsListGoodiesInventory: () => ({ data: api.stock, isLoading: false }),
  getEventGoodsListGoodiesInventoryQueryKey: () => ["stock"],
  eventLogisticsAddTraveller: (...a: unknown[]) => fn("addTraveller")(...a),
  eventLogisticsChangeTraveller: (...a: unknown[]) => fn("changeTraveller")(...a),
  eventLogisticsRemoveTraveller: (...a: unknown[]) => fn("removeTraveller")(...a),
  eventLogisticsGenerateBooth: (...a: unknown[]) => fn("generateBooth")(...a),
  eventLogisticsChangeBoothItem: (...a: unknown[]) => fn("changeBooth")(...a),
  eventLogisticsAllocateGoodies: (...a: unknown[]) => fn("allocate")(...a),
  eventLogisticsChangeAllocation: (...a: unknown[]) => fn("changeAllocation")(...a),
  eventLogisticsRemoveAllocation: (...a: unknown[]) => fn("removeAllocation")(...a),
  eventLogisticsAddShipment: (...a: unknown[]) => fn("addShipment")(...a),
  eventLogisticsChangeShipment: (...a: unknown[]) => fn("changeShipment")(...a),
  eventLogisticsRemoveShipment: (...a: unknown[]) => fn("removeShipment")(...a),
  eventLogisticsAddPromotion: (...a: unknown[]) => fn("addPromotion")(...a),
  eventLogisticsChangePromotion: (...a: unknown[]) => fn("changePromotion")(...a),
  eventLogisticsRemovePromotion: (...a: unknown[]) => fn("removePromotion")(...a),
  eventLogisticsOpenPromotionPiece: (...a: unknown[]) => fn("openPiece")(...a),
  eventLogisticsGenerateOnsite: (...a: unknown[]) => fn("generateOnsite")(...a),
  eventLogisticsChangeOnsiteCheck: (...a: unknown[]) => fn("changeOnsite")(...a),
  eventGoodsAddGoodiesItem: (...a: unknown[]) => fn("addItem", () => [])(...a),
  eventGoodsChangeGoodiesItem: (...a: unknown[]) => fn("changeItem", () => [])(...a),
  eventGoodsListGoodiesInventory: vi.fn(),
  eventLogisticsAskForGoodiesSuggestion: vi.fn(), getEventLogisticsGoodiesSuggestionQueryKey: () => ["suggestion"], useEventLogisticsGoodiesSuggestion: () => ({ data: undefined }),
}));
vi.mock("@/shared/session/me", () => ({ useCan: () => true }));
vi.mock("react-router-dom", async (load) => ({ ...(await load<object>()), Link: ({ to, children, ...rest }: { to: string; children: unknown }) => <a href={to} {...rest}>{children as never}</a> }));
vi.mock("@/shared/api/generated/events/events", () => ({ useGetEventSlotStatus: () => ({ data: [], isError: false }) }));

const base = (fields: object = {}) => ({
  can_edit: true,
  summary: { travel_items_total: 4, travel_items_done: 1, booth_total: 2, booth_decided: 1, booth_covered: 1, goodies_short: 1, shipments_open: 1, promotion_done: 0, promotion_total: 1, onsite_done: 0, onsite_total: 1 },
  travellers: [{ id: "t1", event_id: "e1", user: { id: "u1", name: "Ada" }, international: true, region: "london", items: [
    { key: "flights", label: "Flights booked", status: "done", note: null, amount: "412.50", currency: "USD", vat_included: false },
    { key: "transport", label: "Local transport", status: "pending", note: null, suggestion: "public transport" },
  ] }],
  booth: [
    { id: "b1", group: "Structure", key: "backdrop_frame", name: "Backdrop frame", status: "covered_by_package", qty: 1, amount: "1128.00", currency: "GBP", vat_included: true },
    { id: "b2", group: "Furniture", key: "table", name: "6-foot table", status: null, qty: 2, amount: null, currency: null, vat_included: null },
  ],
  goodies: [{ id: "g1", event_id: "e1", item_id: "i1", item: "Notebook", qty: 2, assigned_guest: "Dana Reed", given_at: null, on_hand: 1, shortfall: 1 }],
  shipments: [{ id: "s1", event_id: "e1", from_place: "SF office", to_place: "Venue", carrier: "DHL", tracking: null, eta: "2026-12-01", status: "planned", items: "Backdrop", return_label: true, amount: "90.00", currency: "GBP", vat_included: false }],
  promotions: [{ id: "p1", event_id: "e1", type: "email", title: "What to expect", link: null, status: "planned", owner: { id: "u1", name: "Ada" }, due_at: null }],
  onsite: [{ id: "o1", event_id: "e1", key: "meeting_qr", name: "Meeting QR code works", status: "pending", tested_at: null, tested_by: null, note: null }],
  ...fields,
});

beforeEach(() => {
  api.view = base();
  api.stock = [{ id: "i1", item: "Notebook", kind: "premium", quantity: 1, location: "sf_office", condition: "new", reusable: false, allocated_to_upcoming: 2 }];
  api.setData.mockClear();
  for (const call of Object.values(api.calls)) call.mockClear();
});

describe("event logistics", () => {
  it("shows a traveller's items, the transport suggestion and the cost with its currency", () => {
    render(<TravelGrid eventId="e1" />);
    expect(screen.getByText("Suggested: public transport")).toBeTruthy();
    expect(screen.getByText("USD 412.5 (no VAT)")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Ada Flights booked"), { target: { value: "pending" } });
    expect(api.calls.changeTraveller).toHaveBeenCalledWith("e1", "t1", { items: { flights: { status: "pending" } } });
  });

  it("adds a traveller", async () => {
    render(<TravelGrid eventId="e1" />);
    fireEvent.change(screen.getByLabelText("Traveller"), { target: { value: "u1" } });
    fireEvent.change(screen.getByLabelText("Region"), { target: { value: "london" } });
    fireEvent.click(screen.getByLabelText("International"));
    fireEvent.click(screen.getByText("Add traveller"));
    await waitFor(() => expect(api.calls.addTraveller).toHaveBeenCalledWith("e1", { user_id: "u1", international: true, region: "london" }));
  });

  it("lists every booth item, covered ones included, and marks one", () => {
    render(<BoothChecklist eventId="e1" />);
    expect(screen.getByText("Backdrop frame")).toBeTruthy();
    expect(screen.getByText("1 of 2 decided · 1 covered by the package")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("6-foot table status"), { target: { value: "to_ship" } });
    expect(api.calls.changeBooth).toHaveBeenCalledWith("e1", "b2", { status: "to_ship" });
  });

  it("offers to start the checklist when there is none", () => {
    api.view = base({ booth: [], summary: { ...base().summary, booth_total: 0 } });
    render(<BoothChecklist eventId="e1" />);
    fireEvent.click(screen.getByText("Start the booth checklist"));
    expect(api.calls.generateBooth).toHaveBeenCalledWith("e1");
  });

  it("shows a shortfall and allocates for a named guest", async () => {
    render(<GoodiesAndShipments eventId="e1" />);
    expect(screen.getAllByText("Short by 1").length).toBeGreaterThan(0);
    expect(screen.getByText(/for Dana Reed/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Goodie"), { target: { value: "i1" } });
    fireEvent.change(screen.getByLabelText("Guest it is for"), { target: { value: "Lee" } });
    fireEvent.click(screen.getByText("Allocate"));
    await waitFor(() => expect(api.calls.allocate).toHaveBeenCalledWith("e1", { item_id: "i1", qty: 1, assigned_guest: "Lee" }));
    await waitFor(() => expect(api.invalidate).toHaveBeenCalledWith({ queryKey: ["stock"] }));  // the stock on the Setup tab counts it at once
    expect(screen.getByRole("link", { name: "Setup on the Events page" })).toHaveAttribute("href", "/events?tab=setup");
  });

  it("ticks a gift as given", () => {
    render(<GoodiesAndShipments eventId="e1" />);
    fireEvent.click(screen.getByLabelText("Given"));
    expect(api.calls.changeAllocation).toHaveBeenCalledWith("e1", "g1", { given: true });
  });

  it("adds a shipment with a return label and a cost in its own currency", async () => {
    render(<GoodiesAndShipments eventId="e1" />);
    fireEvent.change(screen.getByLabelText("Ship from"), { target: { value: "India office" } });
    fireEvent.click(screen.getByLabelText("Return label"));
    fireEvent.change(screen.getByLabelText("Shipping amount"), { target: { value: "50" } });
    fireEvent.change(screen.getByLabelText("Shipping currency"), { target: { value: "INR" } });
    fireEvent.click(screen.getByText("Add shipment"));
    await waitFor(() => expect(api.calls.addShipment).toHaveBeenCalledWith("e1", expect.objectContaining({ from_place: "India office", return_label: true, amount: "50", currency: "INR", vat_included: null })));
  });

  it("lists promotion and on-site tests, and ticks a test", () => {
    render(<><PromotionList eventId="e1" /><OnsiteChecks eventId="e1" /></>);
    expect(screen.getByText("What to expect")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Meeting QR code works"));
    expect(api.calls.changeOnsite).toHaveBeenCalledWith("e1", "o1", { status: "done" });
  });

  it("booth items have a labelled Owner and Due date, and a change sends just that field", () => {
    api.view = base({ booth: [{ id: "b2", group: "Furniture", key: "table", name: "6-foot table", status: "to_buy", qty: 2, amount: null, currency: null, vat_included: null, owner: { id: "u1", name: "Ada" }, due_date: "2099-01-10" }] });
    render(<BoothChecklist eventId="e1" />);
    expect(screen.getByText("Owner")).toBeTruthy();
    expect(screen.getByText("Due date")).toBeTruthy();
    expect((screen.getByLabelText("6-foot table owner") as HTMLSelectElement).value).toBe("u1");
    fireEvent.change(screen.getByLabelText("6-foot table due date"), { target: { value: "2099-02-01" } });
    expect(api.calls.changeBooth).toHaveBeenCalledWith("e1", "b2", { due_date: "2099-02-01" });
    fireEvent.change(screen.getByLabelText("6-foot table owner"), { target: { value: "" } });
    expect(api.calls.changeBooth).toHaveBeenCalledWith("e1", "b2", { owner_id: null });
  });

  it("an owner who is not on the team list stays visible and the select is never blank", () => {
    api.view = base({ booth: [{ id: "b2", group: "Furniture", key: "table", name: "6-foot table", status: null, qty: 1, owner: { id: "gone", name: "Left Company" }, due_date: null }] });
    render(<BoothChecklist eventId="e1" />);
    const select = screen.getByLabelText("6-foot table owner") as HTMLSelectElement;
    expect(select.value).toBe("gone");
    expect(within(select).getByRole("option", { name: "Left Company" })).toBeTruthy();
    expect(within(select).getByRole("option", { name: "No owner" })).toBeTruthy();
  });

  it("an overdue date on an open item reads in words and in red; a done item is not red", () => {
    const day = (offset: number) => { const d = new Date(); d.setDate(d.getDate() + offset); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
    api.view = base({ can_edit: false, booth: [
      { id: "b1", group: "Structure", key: "a", name: "Open late", status: "to_buy", qty: 1, owner: { id: "u1", name: "Ada" }, due_date: day(-3) },
      { id: "b2", group: "Structure", key: "b", name: "Done late", status: "have", qty: 1, owner: { id: "u1", name: "Ada" }, due_date: day(-3) },
      { id: "b3", group: "Structure", key: "c", name: "Tomorrow", status: "to_buy", qty: 1, owner: null, due_date: day(1) },
    ] });
    render(<BoothChecklist eventId="e1" />);
    const late = screen.getByText(/Due: 3 days ago \(late\)/);
    expect(late.className).toContain("text-danger");
    const fine = screen.getByText("Due: 3 days ago");
    expect(fine.className).not.toContain("text-danger");
    expect(screen.getByText("Due: Tomorrow")).toBeTruthy();
    expect(screen.getAllByText("Owner: Ada").length).toBe(2);
  });

  it("travel has a due date for the trip, and the traveller is its owner", () => {
    api.view = base({ travellers: [{ ...base().travellers[0], due_date: "2099-03-05" }] });
    render(<TravelGrid eventId="e1" />);
    expect(screen.getByText("Owner: Ada (the traveller)")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Ada due date"), { target: { value: "2099-03-09" } });
    expect(api.calls.changeTraveller).toHaveBeenCalledWith("e1", "t1", { due_date: "2099-03-09" });
  });

  it("shipments take an owner and a due date when added and when edited, and the arrival stays", async () => {
    render(<GoodiesAndShipments eventId="e1" />);
    expect(screen.getByText(/arrives 2026-12-01/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Ship from"), { target: { value: "India office" } });
    fireEvent.change(screen.getByLabelText("Shipment owner"), { target: { value: "u1" } });
    fireEvent.change(screen.getByLabelText("Shipment due date"), { target: { value: "2026-11-24" } });
    fireEvent.click(screen.getByText("Add shipment"));
    await waitFor(() => expect(api.calls.addShipment).toHaveBeenCalledWith("e1", expect.objectContaining({ from_place: "India office", owner_id: "u1", due_date: "2026-11-24" })));
    fireEvent.change(screen.getByLabelText("Shipment SF office due date"), { target: { value: "2026-11-25" } });
    expect(api.calls.changeShipment).toHaveBeenCalledWith("e1", "s1", { due_date: "2026-11-25" });
  });

  it("is read-only without the permission", () => {
    api.view = base({ can_edit: false });
    render(<><TravelGrid eventId="e1" /><BoothChecklist eventId="e1" /><GoodiesAndShipments eventId="e1" /></>);
    expect(screen.queryByText("Add traveller")).toBeNull();
    expect(screen.queryByText("Allocate")).toBeNull();
    expect(screen.queryByLabelText("6-foot table status")).toBeNull();
    expect(screen.getByText("Covered by the package")).toBeTruthy();
  });
});

const shown = (label: string) => (screen.getByLabelText(label) as HTMLSelectElement).selectedOptions[0]?.textContent;

describe("status dropdowns never show blank", () => {
  const booth = (status: string | null) => base({ booth: [{ id: "b1", group: "Structure", key: "k", name: "Item", status, qty: 1, amount: null, currency: null, vat_included: null }] });

  it.each([
    ["have", "Have it"], ["covered_by_package", "Covered by the package"], ["to_buy", "To buy"], ["to_ship", "To ship"],
    ["done", "Done"], ["pending", "Pending"], ["not_needed", "Not Applicable"], ["lost_in_post", "Lost in post"],
  ])("booth item stored as %s shows %s", (stored, text) => {
    api.view = booth(stored);
    render(<BoothChecklist eventId="e1" />);
    expect(shown("Item status")).toBe(text);
  });

  it("booth item with no status says Not decided", () => {
    api.view = booth(null);
    render(<BoothChecklist eventId="e1" />);
    expect(shown("Item status")).toBe("Not decided");
  });

  it("travel, promotion and shipment selects show every stored value, and an unknown one", () => {
    api.view = base({
      travellers: [{ id: "t1", event_id: "e1", user: { id: "u1", name: "Ada" }, international: false, region: null, items: [
        { key: "a", label: "Flights", status: "done" }, { key: "b", label: "Hotel", status: "pending" }, { key: "c", label: "Pass", status: "not_needed" }, { key: "d", label: "Taxi", status: "arranged_by_host" },
      ] }],
      promotions: [{ id: "p1", event_id: "e1", type: "post", title: "One", link: null, status: "done", owner: null, due_at: null }, { id: "p2", event_id: "e1", type: "post", title: "Two", link: null, status: "paused", owner: null, due_at: null }],
      shipments: ["planned", "booked", "in_transit", "delivered", "returned", "stuck_at_customs"].map((status, i) => ({ id: `s${i}`, event_id: "e1", from_place: `P${i}`, to_place: "V", carrier: null, tracking: null, eta: null, status, items: null, return_label: false, amount: null, currency: null, vat_included: null })),
    });
    render(<><TravelGrid eventId="e1" /><PromotionList eventId="e1" /><GoodiesAndShipments eventId="e1" /></>);
    expect([shown("Ada Flights"), shown("Ada Hotel"), shown("Ada Pass"), shown("Ada Taxi")]).toEqual(["Done", "Pending", "Not Applicable", "Arranged by host"]);
    expect([shown("One status"), shown("Two status")]).toEqual(["Done", "Paused"]);
    expect([0, 1, 2, 3, 4, 5].map((i) => shown(`Shipment P${i} status`))).toEqual(["Planned", "Booked", "In transit", "Delivered", "Returned", "Stuck at customs"]);
  });
});

describe("the Logistics tab layout", () => {
  const scroll = vi.fn();
  beforeEach(() => {
    scroll.mockClear();
    Element.prototype.scrollIntoView = scroll;
    window.localStorage.clear();
  });

  it("is one column with no two-column grid on the sections", () => {
    const { container } = render(<LogisticsTab eventId="e1" />);
    expect(container.querySelector('[class*="grid-cols-2"]')).toBeNull();
    expect(container.querySelector('[class*="lg:grid-cols"]')).toBeNull();
    expect((container.firstElementChild as HTMLElement).className).toContain("flex-col");
  });

  it("lists every section in the jump bar and scrolls to the one clicked", () => {
    render(<LogisticsTab eventId="e1" />);
    const bar = screen.getByRole("navigation", { name: "Logistics sections" });
    const names = within(bar).getAllByRole("button").map((b) => b.textContent);
    expect(names).toEqual(["Travel", "Booth", "Goodies for this event", "Shipments", "Promotion", "On-site tools"]);
    expect(screen.queryByText("Goodies inventory")).toBeNull();  // the stock moved to the Events page, Setup tab
    expect(document.querySelectorAll("section[id^='logistics-']").length).toBe(names.length);
    fireEvent.click(within(bar).getByText("On-site tools"));
    expect(scroll).toHaveBeenCalledWith({ behavior: "smooth", block: "start" });
  });

  it("shows each section's count and done count", () => {
    render(<LogisticsTab eventId="e1" />);
    expect(screen.getByRole("heading", { name: /Booth.*2 items.*1 of 2 decided/ })).toBeTruthy();
    expect(screen.getByRole("heading", { name: /Travel.*1 traveller.*1 of 4 items done/ })).toBeTruthy();
    expect(screen.getByRole("heading", { name: /On-site tools.*1 test.*0 of 1 tested/ })).toBeTruthy();
  });

  it("folds a section away, keeps its heading, remembers it, and the jump bar opens it again", () => {
    const { unmount } = render(<LogisticsTab eventId="e1" />);
    const header = () => within(screen.getByRole("heading", { name: /^Booth/ })).getByRole("button");
    expect(header().getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(header());
    expect(header().getAttribute("aria-expanded")).toBe("false");
    expect(screen.getByRole("heading", { name: /Booth/ })).toBeTruthy();
    expect(document.getElementById("logistics-booth-body")?.hidden).toBe(true);
    unmount();
    render(<LogisticsTab eventId="e1" />);
    expect(header().getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(within(screen.getByRole("navigation", { name: "Logistics sections" })).getByText("Booth"));
    expect(header().getAttribute("aria-expanded")).toBe("true");
  });

  it("starts with every section open", () => {
    render(<LogisticsTab eventId="e1" />);
    expect(document.querySelectorAll("section[id^='logistics-'] button[aria-expanded='false']").length).toBe(0);
  });
});

describe("A roundtable or webinar has no booth, travel, shipment or goodies work (E4)", () => {
  const empty = { event_type: "webinar", summary: { travel_items_total: 0, travel_items_done: 0, booth_total: 0, booth_decided: 0, booth_covered: 0, goodies_short: 0, shipments_open: 0, promotion_done: 0, promotion_total: 1, onsite_done: 0, onsite_total: 0 }, travellers: [], booth: [], goodies: [], shipments: [], onsite: [] };

  it("leaves those sections out and says why, keeping Promotion", () => {
    api.view = base(empty);
    render(<LogisticsTab eventId="e1" />);
    expect(screen.getByText(/Not needed for a webinar: travel, booth, goodies for this event, shipments, on-site tools\./)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Booth" })).toBeNull();
    expect(screen.getByRole("button", { name: "Promotion" })).toBeTruthy();
  });

  it("keeps a section someone already filled in, and shows everything for a tradeshow", () => {
    api.view = base({ ...empty, event_type: "roundtable", booth: base().booth });
    const { unmount } = render(<LogisticsTab eventId="e1" />);
    expect(screen.getByRole("button", { name: "Booth" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Travel" })).toBeNull();
    unmount();
    api.view = base({ event_type: "tradeshow" });
    render(<LogisticsTab eventId="e1" />);
    expect(screen.queryByText(/Not needed for/)).toBeNull();
    expect(screen.getByRole("button", { name: "Travel" })).toBeTruthy();
  });
});

describe("promotion items and Review and send (E46-3)", () => {
  it("opens a piece from an item and shows where an opened piece stands", async () => {
    render(<PromotionList eventId="e1" />);
    fireEvent.click(screen.getByRole("button", { name: "Open in Review and send" }));
    await waitFor(() => expect(api.calls.openPiece).toHaveBeenCalledWith("e1", "p1"));
  });

  it("shows the piece's status instead of the button, and a posted link", () => {
    api.view = base({ promotions: [{ id: "p1", event_id: "e1", type: "post", title: "Launch", link: null, status: "in_progress", owner: null, due_at: null, piece: { id: "c1", status: "posted", posted_url: "https://example.com/post", posted_at: null } }] });
    render(<PromotionList eventId="e1" />);
    expect(screen.queryByRole("button", { name: "Open in Review and send" })).toBeNull();
    expect(screen.getByTestId("promotion-piece")).toHaveTextContent("Review and send: Posted");
    expect(screen.getByRole("link", { name: "Posted" })).toHaveAttribute("href", "https://example.com/post");
  });
});
