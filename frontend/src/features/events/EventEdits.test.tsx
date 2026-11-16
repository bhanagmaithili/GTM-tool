import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AddChecklistItemForm } from "./AddChecklistItemForm";
import { EditDetailsDialog } from "./EditDetailsDialog";
import { toCents } from "./labels";

const api = vi.hoisted(() => ({ update: vi.fn(async () => ({})), add: vi.fn(async () => []) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Ada" }, { id: "u2", name: "Bo" }] }) }));
vi.mock("@/shared/api/generated/events/events", () => ({ updateCrmEvent: api.update, addEventChecklistItem: api.add }));

const event = { id: "e1", name: "London Summit", location: "ExCeL", city: "London", organiser: "Org", date_start: "2026-12-01", date_end: "2026-12-03", expected_cost_cents: 3350000, currency: "USD", owner: null, beacon_attending: true, beacon_people: [], status: "Quoted", type: "tradeshow" };

beforeEach(() => { api.update.mockClear(); api.add.mockClear(); });

describe("Edit details dialog", () => {
  it("converts major units to cents", () => {
    expect(toCents("33,500.50")).toBe(3350050);
    expect(toCents("")).toBeNull();
    expect(toCents("abc")).toBeUndefined();
  });

  it("sends only the changed fields, with the cost in cents", async () => {
    const onSaved = vi.fn();
    render(<EditDetailsDialog eventId="e1" event={event as never} onClose={vi.fn()} onSaved={onSaved} />);
    fireEvent.change(screen.getByLabelText("Owner"), { target: { value: "u2" } });
    fireEvent.change(screen.getByLabelText("Expected cost"), { target: { value: "40000" } });
    fireEvent.change(screen.getByLabelText("Currency"), { target: { value: "GBP" } });
    fireEvent.click(screen.getByRole("button", { name: "Save details" }));
    await waitFor(() => expect(api.update).toHaveBeenCalled());
    expect(api.update).toHaveBeenCalledWith("e1", { owner_id: "u2", expected_cost_cents: 4000000, currency: "GBP" });
    expect(onSaved).toHaveBeenCalled();
  });

  it("refuses an end date before the start and a cost that is not a number, sending nothing", async () => {
    render(<EditDetailsDialog eventId="e1" event={event as never} onClose={vi.fn()} onSaved={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("End date"), { target: { value: "2026-11-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Save details" }));
    expect(await screen.findByText("The end date is before the start date")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("End date"), { target: { value: "2026-12-03" } });
    fireEvent.change(screen.getByLabelText("Expected cost"), { target: { value: "lots" } });
    fireEvent.click(screen.getByRole("button", { name: "Save details" }));
    expect(await screen.findByText("Expected cost must be a number, like 33500")).toBeInTheDocument();
    expect(api.update).not.toHaveBeenCalled();
  });
});

describe("Add checklist item form", () => {
  it("needs a label", async () => {
    render(<AddChecklistItemForm eventId="e1" onAdded={vi.fn()} onCancel={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Add item" }));
    expect(await screen.findByText("Say what needs doing")).toBeInTheDocument();
    expect(api.add).not.toHaveBeenCalled();
  });

  it("sends the item with stage, owner, due date and required", async () => {
    const onAdded = vi.fn();
    render(<AddChecklistItemForm eventId="e1" onAdded={onAdded} onCancel={vi.fn()} />);
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(expect.arrayContaining(["Proposed", "Qualified", "Quoted", "Approved", "Confirmed", "Done"]));
    fireEvent.change(screen.getByLabelText("What needs doing"), { target: { value: "Booth artwork" } });
    fireEvent.change(screen.getByLabelText("Stage"), { target: { value: "Approved" } });
    fireEvent.change(screen.getByLabelText("Group (optional)"), { target: { value: "Design" } });
    fireEvent.change(screen.getByLabelText("Owner"), { target: { value: "u1" } });
    fireEvent.change(screen.getByLabelText("Due date"), { target: { value: "2026-11-25" } });
    fireEvent.click(screen.getByLabelText("Required"));
    fireEvent.click(screen.getByRole("button", { name: "Add item" }));
    await waitFor(() => expect(api.add).toHaveBeenCalled());
    expect(api.add).toHaveBeenCalledWith("e1", { stage: "Approved", label: "Booth artwork", required: true, group: "Design", owner_id: "u1", due_date: "2026-11-25" });
    expect(onAdded).toHaveBeenCalled();
  });
});
