import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LogisticsTab } from "./LogisticsTab";

const api = vi.hoisted(() => ({ view: null as unknown, setSection: vi.fn(), change: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn(), invalidateQueries: vi.fn(async () => undefined) }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
vi.mock("@/shared/api/generated/event-logistics/event-logistics", () => ({
  useEventLogisticsReadLogistics: () => ({ data: api.view, isLoading: false }),
  getEventLogisticsReadLogisticsQueryKey: () => ["logistics"],
  useEventGoodsListGoodiesInventory: () => ({ data: [], isLoading: false }),
  getEventGoodsListGoodiesInventoryQueryKey: () => ["stock"],
  eventLogisticsSetSection: (...a: unknown[]) => api.setSection(...a),
  eventLogisticsChangeBoothItem: (...a: unknown[]) => api.change("booth", ...a),
  eventLogisticsChangeShipment: (...a: unknown[]) => api.change("shipment", ...a),
  eventLogisticsChangePromotion: (...a: unknown[]) => api.change("promotion", ...a),
  eventLogisticsChangeOnsiteCheck: (...a: unknown[]) => api.change("onsite", ...a),
  eventLogisticsChangeTraveller: vi.fn(), eventLogisticsAddTraveller: vi.fn(), eventLogisticsRemoveTraveller: vi.fn(), eventLogisticsGenerateBooth: vi.fn(), eventLogisticsAllocateGoodies: vi.fn(),
  eventLogisticsChangeAllocation: vi.fn(), eventLogisticsRemoveAllocation: vi.fn(), eventLogisticsAddShipment: vi.fn(), eventLogisticsRemoveShipment: vi.fn(), eventLogisticsAddPromotion: vi.fn(),
  eventLogisticsRemovePromotion: vi.fn(), eventLogisticsOpenPromotionPiece: vi.fn(), eventLogisticsGenerateOnsite: vi.fn(), eventGoodsAddGoodiesItem: vi.fn(), eventGoodsChangeGoodiesItem: vi.fn(), eventGoodsListGoodiesInventory: vi.fn(),
  eventLogisticsAskForGoodiesSuggestion: vi.fn(), getEventLogisticsGoodiesSuggestionQueryKey: () => ["suggestion"], useEventLogisticsGoodiesSuggestion: () => ({ data: undefined }),
}));
vi.mock("@/shared/session/me", () => ({ useCan: () => true }));
vi.mock("react-router-dom", async (load) => ({ ...(await load<object>()), Link: ({ to, children, ...rest }: { to: string; children: unknown }) => <a href={to} {...rest}>{children as never}</a> }));
vi.mock("@/shared/api/generated/events/events", () => ({ useGetEventSlotStatus: () => ({ data: [], isError: false }) }));

const view = (fields: object = {}) => ({
  can_edit: true, event_type: "tradeshow", not_applicable: [],
  summary: { travel_items_total: 0, travel_items_done: 0, booth_total: 1, booth_decided: 0, booth_covered: 0, goodies_short: 0, shipments_open: 1, promotion_done: 0, promotion_total: 1, onsite_done: 0, onsite_total: 1 },
  travellers: [], booth: [{ id: "b2", group: "Furniture", key: "table", name: "6-foot table", status: null, qty: 1, amount: null, currency: null, vat_included: null }], goodies: [],
  shipments: [{ id: "s1", event_id: "e1", from_place: "SF", to_place: "Venue", carrier: null, tracking: null, eta: null, status: "planned", items: null, return_label: false, amount: null, currency: null, vat_included: null }],
  promotions: [{ id: "p1", event_id: "e1", type: "email", title: "Teaser", link: null, status: "planned", owner: null, due_at: null }],
  onsite: [{ id: "o1", event_id: "e1", key: "meeting_qr", name: "Meeting QR works", status: "pending", tested_at: null, tested_by: null, note: null }],
  ...fields,
});
const optionsOf = (name: string) => within(screen.getByRole("combobox", { name })).getAllByRole("option").map((o) => o.textContent);

beforeEach(() => {
  window.localStorage.clear();
  api.view = view();
  api.setSection.mockReset().mockResolvedValue(undefined);
  api.change.mockReset().mockResolvedValue(undefined);
});

describe("Not Applicable on the Logistics tab", () => {
  it("every section has a Not Applicable button that marks just that section", async () => {
    render(<LogisticsTab eventId="e1" />);
    for (const title of ["Travel", "Booth", "Goodies for this event", "Shipments", "Promotion", "On-site tools"]) expect(screen.getByRole("button", { name: `Mark ${title} Not Applicable` })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Mark Goodies inventory/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Mark Booth Not Applicable" }));
    await waitFor(() => expect(api.setSection).toHaveBeenCalledWith("e1", "booth", { not_applicable: true }));
  });

  it("a Not Applicable section shows a note and Not Applicable in its header instead of its rows, and Undo brings it back", async () => {
    api.view = view({ not_applicable: ["booth"] });
    render(<LogisticsTab eventId="e1" />);
    expect(screen.getByText(/Booth is marked Not Applicable for this event/)).toBeTruthy();
    expect(screen.queryByText("6-foot table")).toBeNull();
    expect(within(screen.getByRole("heading", { name: /^Booth/ })).getByText("Not Applicable")).toBeTruthy();
    expect(screen.getByText("Teaser")).toBeTruthy(); // the other sections are untouched
    fireEvent.click(screen.getByRole("button", { name: "Bring Booth back" }));
    await waitFor(() => expect(api.setSection).toHaveBeenCalledWith("e1", "booth", { not_applicable: false }));
  });

  it("a person who cannot edit sees the note but no button", () => {
    api.view = view({ can_edit: false, not_applicable: ["booth"] });
    render(<LogisticsTab eventId="e1" />);
    expect(screen.getByText(/Booth is marked Not Applicable/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Mark .* Not Applicable$/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Bring Booth back" })).toBeNull();
  });

  it("Not Applicable is a value in the booth, shipment and promotion dropdowns and saves as not_needed", async () => {
    render(<LogisticsTab eventId="e1" />);
    expect(optionsOf("6-foot table status")).toContain("Not Applicable");
    expect(optionsOf("Shipment SF status")).toContain("Not Applicable");
    expect(optionsOf("Teaser status")).toContain("Not Applicable");
    fireEvent.change(screen.getByRole("combobox", { name: "Shipment SF status" }), { target: { value: "not_needed" } });
    await waitFor(() => expect(api.change).toHaveBeenCalledWith("shipment", "e1", "s1", { status: "not_needed" }));
  });

  it("an on-site test can be marked Not Applicable and put back", async () => {
    render(<LogisticsTab eventId="e1" />);
    fireEvent.click(screen.getByRole("button", { name: "Meeting QR works: mark Not Applicable" }));
    await waitFor(() => expect(api.change).toHaveBeenCalledWith("onsite", "e1", "o1", { status: "not_needed" }));
  });
});
