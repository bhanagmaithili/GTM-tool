import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MeRead } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { EventsSection } from "./EventsSection";

vi.mock("./EventApprovalsCard", () => ({ EventApprovalsCard: () => <p>Event approvals card</p> }));
vi.mock("./OverdueEscalationCard", () => ({ OverdueEscalationCard: () => <p>Overdue escalation card</p> }));
vi.mock("./FitThresholdsCard", () => ({ FitThresholdsCard: () => <p>Fit thresholds card</p> }));

const api = vi.hoisted(() => ({
  view: null as unknown, people: [] as unknown[], sweep: vi.fn(async () => ({ run_id: "r" })), create: vi.fn(), remove: vi.fn(async () => undefined), confirm: vi.fn(async () => undefined), reject: vi.fn(async () => undefined), save: vi.fn(),
}));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn(), invalidateQueries: vi.fn(async () => undefined) }) }));
vi.mock("@/shared/api/generated/events/events", () => ({
  useListCrmEvents: () => ({ data: api.view, isLoading: false, error: null }),
  useListEventParticipants: () => ({ data: api.people, isLoading: false, error: null }),
  getListCrmEventsQueryKey: () => ["events"],
  getListEventParticipantsQueryKey: () => ["participants"],
  sweepCrmEvent: api.sweep,
  createCrmEvent: api.create,
  updateCrmEvent: vi.fn(),
  deleteCrmEvent: api.remove,
  saveEventSettings: api.save,
  confirmEventParticipation: api.confirm,
  rejectEventParticipation: api.reject,
}));
vi.mock("@/features/events/during/api", () => ({ useRoutingSetting: () => ({ query: { data: { owner_routing_on: false }, isLoading: false }, save: { mutate: vi.fn(), isPending: false } }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Ada" }] }) }));

const row = (fields: object = {}) => ({ id: "e1", name: "TSIA World", website: "https://tsia.example", location: "Las Vegas", date_start: "2026-11-20", date_end: "2026-11-22", edition_year: 2026, beacon_attending: true, beacon_people: [{ id: "u1", name: "Ada" }], notes: null, last_swept_at: null, last_run_status: null, last_run_error: null, sweeping: false, confirmed_count: 3, unconfirmed_count: 1, ...fields });
const overview = (fields: object = {}) => ({ can_edit: true, weekly_enabled: false, schedule_allowed: true, slot_ready: true, connected: true, items: [row()], ...fields });
const participant = (fields: object = {}) => ({ id: "p1", company_id: "c1", company_name: "Clio", domain: "clio.com", deal_id: null, edition_year: 2026, role: "sponsor", event_date: null, source_url: "https://tsia.example/s", matched_on: "name", matched_text: "CLIO", confirmed: false, segment: "hot", owner: { id: "o1", name: "Olu" }, contacts: [{ name: "Jane Doe", title: "VP Services" }], ...fields });

const adminMe = { role: "admin", is_admin: true, capabilities: [] } as unknown as MeRead;
const marketingMe = { role: "marketing", is_admin: false, capabilities: ["manage_events"] } as unknown as MeRead;

function show(canEdit = true, me: MeRead = adminMe) {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <EventsSection canEdit={canEdit} me={me} />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("Settings: Events", () => {
  beforeEach(() => {
    api.view = overview();
    api.people = [participant()];
    api.sweep.mockClear();
    api.create.mockReset().mockResolvedValue(overview());
    api.remove.mockClear();
    api.confirm.mockClear();
    api.reject.mockClear();
  });

  it("shows the Event approvals card to an admin and not to Marketing or a reader", () => {
    show(true, adminMe);
    expect(screen.getByText("Event approvals card")).toBeTruthy();
  });

  it("hides the Event approvals card from Marketing and from a read-only viewer", () => {
    show(true, marketingMe);
    expect(screen.queryByText("Event approvals card")).toBeNull();
  });

  it("hides the Event approvals card when the section is read only", () => {
    show(false, adminMe);
    expect(screen.queryByText("Event approvals card")).toBeNull();
  });

  it("lists each event with who's going and what's been found", () => {
    show();
    expect(screen.getByText("TSIA World")).toBeTruthy();
    expect(screen.getByText("Ada")).toBeTruthy();
    expect(screen.getByText("1 to confirm")).toBeTruthy();
    expect(screen.getByText("Never")).toBeTruthy();
  });

  it("opens who's taking part, and lets a person settle a short-name match", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Show who's taking part" }));
    expect(screen.getByRole("link", { name: "Clio" })).toBeTruthy();
    expect(screen.getByText(/We know Jane Doe \(VP Services\)/)).toBeTruthy();
    expect(screen.getByText(/CLIO/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(api.confirm).toHaveBeenCalledWith("p1"));
    fireEvent.click(screen.getByRole("button", { name: "Not them" }));
    await waitFor(() => expect(api.reject).toHaveBeenCalledWith("p1"));
  });

  it("starts a sweep, but not while one's going or with no slot", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Sweep" }));
    await waitFor(() => expect(api.sweep).toHaveBeenCalledWith("e1"));
  });

  it.each([[{ items: [row({ sweeping: true })] }], [{ slot_ready: false }]])("doesn't offer a sweep it can't run: %j", (fields) => {
    api.view = overview(fields);
    show();
    expect((screen.getByRole("button", { name: "Sweep" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("says when a sweep failed", () => {
    api.view = overview({ items: [row({ last_run_status: "failed", last_run_error: "Timed out" })] });
    show();
    expect(screen.getByText("Failed")).toBeTruthy();
  });

  it("adds an event, needing only a name", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: /Add event/ }));
    const dialog = screen.getByRole("dialog");
    const save = within(dialog).getByRole("button", { name: "Save" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: " New Summit " } });
    fireEvent.click(save);
    await waitFor(() => expect(api.create).toHaveBeenCalledWith(expect.objectContaining({ name: "New Summit", website: null, date_start: null })));
  });

  it("asks before deleting", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(api.remove).not.toHaveBeenCalled();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(api.remove).toHaveBeenCalledWith("e1"));
  });

  it("only reads for someone who can't change it", () => {
    api.view = overview({ can_edit: false });
    show(false);
    expect(screen.queryByRole("button", { name: /Add event/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Sweep" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show who's taking part" }));
    expect(screen.getByRole("link", { name: "Clio" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Confirm" })).toBeNull();
  });
});
