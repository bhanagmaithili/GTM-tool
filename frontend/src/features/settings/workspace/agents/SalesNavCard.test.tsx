import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { SalesNavCard } from "./SalesNavCard";

const api = vi.hoisted(() => ({ view: null as unknown, savePerson: vi.fn(), fill: vi.fn(async () => ({ queued: 2, retried: 0, removed: 0 })), save: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn(), invalidateQueries: vi.fn() }) }));
vi.mock("@/shared/api/generated/watchtower/watchtower", () => ({
  useGetSalesnavSettings: () => ({ data: api.view, isLoading: false, error: null }),
  useGetSalesnavCalibration: () => ({ data: { received_at: "2026-10-29T10:00:00", payload: { selectors: "ok" } }, isLoading: false, error: null }),
  getGetSalesnavSettingsQueryKey: () => ["salesnav"],
  saveSalesnavSettings: api.save,
  saveSalesnavPerson: api.savePerson,
  fillSalesnavQueues: api.fill,
}));

const person = (fields: object) => ({ user: { id: "u1", name: "Pravalika" }, enabled: true, saves_enabled: false, last_sync_at: null, last_client: null, alerts_read: 7, signals_stored: 5, saves_today: 3, errors_today: 1, last_error: "Button missing", pending: 4, saved_total: 9, calibration_at: "2026-10-29T10:00:00", ...fields });
const overview = (fields: object = {}) => ({ can_edit: true, settings: { enabled: true, save_cap: 10, max_alert_pages: 3, list_name: "Beacon Watch", min_delay_s: 20, max_delay_s: 45 }, people: [person({})], signado_connected: false, last_filled_on: null, ...fields });

function show() {
  render(
    <TooltipProvider>
      <SalesNavCard />
    </TooltipProvider>,
  );
}

describe("Sales Navigator extension", () => {
  beforeEach(() => {
    api.view = overview();
    api.savePerson.mockReset().mockResolvedValue(overview());
    api.fill.mockClear();
  });

  it("shows each AE's sync log and says Signado isn't connected", () => {
    show();
    expect(screen.getByText("Pravalika")).toBeTruthy();
    for (const number of ["7", "5", "3", "1", "4"]) expect(screen.getAllByText(number).length).toBeGreaterThan(0);
    expect(screen.getByText("Not connected")).toBeTruthy();
    expect(screen.getByText("Never")).toBeTruthy();
  });

  it("says who's waiting for their Watchtower to see Sales Navigator (spec 48.7)", () => {
    api.view = overview({ people: [person({}), person({ user: { id: "u2", name: "Sandeep" }, salesnav_seen_at: "2026-11-03T10:00:00" })] });
    show();
    expect(screen.getAllByText("Waiting for Sales Navigator")).toHaveLength(1);
  });

  it("turns one person's saves on once there's a calibration", async () => {
    show();
    fireEvent.click(screen.getByRole("switch", { name: "Saves for Pravalika" }));
    await waitFor(() => expect(api.savePerson).toHaveBeenCalledWith("u1", { saves_enabled: true }));
  });

  it("lets an admin turn saves on with no calibration, or upload one", async () => {
    api.view = overview({ people: [person({ calibration_at: null })] });
    show();
    expect(screen.getByRole("button", { name: "Upload" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("switch", { name: "Saves for Pravalika" }));
    await waitFor(() => expect(api.savePerson).toHaveBeenCalledWith("u1", { saves_enabled: true }));
  });

  it("shows the calibration to review", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Review" }));
    expect((await screen.findByText(/selectors/)).textContent).toContain('"ok"');
  });

  it("won't save a shortest wait over the longest", () => {
    show();
    fireEvent.change(screen.getByRole("spinbutton", { name: "Shortest wait between saves" }), { target: { value: "90" } });
    expect((screen.getByRole("button", { name: /Save/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("is read-only for someone who can't change it", () => {
    api.view = overview({ can_edit: false });
    show();
    expect(screen.queryByRole("button", { name: /Refill/ })).toBeNull();
    expect((screen.getByRole("switch", { name: "Extension for Pravalika" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("refills the lists on demand", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: /Refill/ }));
    await waitFor(() => expect(api.fill).toHaveBeenCalled());
  });
});
