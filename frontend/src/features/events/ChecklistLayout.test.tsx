import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ChecklistItemView } from "@/shared/api/generated/model";
import { AddChecklistItemForm } from "./AddChecklistItemForm";
import { ChecklistPanel } from "./ChecklistPanel";
import { ITEM_STATUS_LABELS } from "./labels";

const add = vi.fn();
vi.mock("@/shared/api/generated/events/events", () => ({ changeEventChecklistItem: vi.fn(), commentOnEventChecklistItem: vi.fn(), generateEventChecklist: vi.fn(), addEventChecklistItem: (...args: unknown[]) => add(...args), getEventChecklistSuggestionsQueryKey: () => ["s"], tailorEventChecklist: vi.fn(), useEventChecklistSuggestions: () => ({ data: undefined }), useGetEventSlotStatus: () => ({ data: [], isError: false }) }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Bhavya Chandrasekharan" }] }) }));

const item = (over: Partial<ChecklistItemView> & { id: string }) => ({ label: `Task ${over.id}`, status: "pending", bucket: "due", required: false, stage: "Quoted", owner_kind: "marketing", history: [], ...over }) as unknown as ChecklistItemView;
const view = (items: ChecklistItemView[], canEdit = true) => render(<QueryClientProvider client={new QueryClient()}><ChecklistPanel eventId="e1" canEdit={canEdit} items={items} onChange={() => undefined} /></QueryClientProvider>);

describe("checklist layout", () => {
  beforeEach(() => add.mockReset());

  it("shows every status value with its label, including an unknown one", () => {
    const keys = [...Object.keys(ITEM_STATUS_LABELS), "not_needed", "in_progress", "weird_state"];
    view(keys.map((key, i) => item({ id: String(i), status: key })));
    keys.forEach((key, i) => {
      const text = (screen.getByLabelText(`Status of Task ${i}`) as HTMLSelectElement).selectedOptions[0]?.textContent;
      expect(text).toBeTruthy();
      expect(text).toBe(ITEM_STATUS_LABELS[key] ?? (key === "not_needed" ? "Not needed" : key === "in_progress" ? "In progress" : "Weird state"));
    });
  });

  it("wraps rows instead of overflowing: wrap classes, no fixed widths, select full width on mobile", () => {
    view([item({ id: "1", label: "A very long label ".repeat(10), group: "Contract review", owner: { id: "u", name: "Someone With A Long Name" } as never, due_date: "2026-12-03" })]);
    const select = screen.getByLabelText(/Status of/);
    expect(select.className).toContain("w-full");
    expect(select.parentElement?.className).toContain("flex-wrap");
    const li = select.closest("li") as HTMLElement;
    expect(li.className).toContain("min-w-0");
    expect(li.innerHTML).not.toMatch(/(^|\s)w-\d/);
    expect(li.querySelector(".break-words")).not.toBeNull();
  });

  it("shows No owner when an item has none, and the owner name when it has", () => {
    view([item({ id: "1" }), item({ id: "2", owner: { id: "u", name: "Priya" } as never })]);
    expect(screen.getByText("No owner")).toBeTruthy();
    expect(screen.getByText("Priya")).toBeTruthy();
  });

  it("folds each group, keeps its heading and count, and starts Done folded", () => {
    view([item({ id: "1", bucket: "overdue" }), item({ id: "2" }), item({ id: "3", bucket: "not_ready" }), item({ id: "4", bucket: "done" }), item({ id: "5", bucket: "done" })]);
    const doneButton = screen.getByRole("button", { name: "Done (2)" });
    expect(doneButton.getAttribute("aria-expanded")).toBe("false");
    const overdue = screen.getByRole("button", { name: "Overdue (1)" });
    expect(overdue.getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(overdue);
    expect(overdue.getAttribute("aria-expanded")).toBe("false");
    expect(screen.getByRole("button", { name: "Overdue (1)" })).toBeTruthy();
    expect(document.getElementById(overdue.getAttribute("aria-controls") as string)?.hidden).toBe(true);
    fireEvent.click(doneButton);
    expect(document.getElementById(doneButton.getAttribute("aria-controls") as string)?.hidden).toBe(false);
  });

  it("keeps every action reachable: Add item, Add missing items, History per item", () => {
    view([item({ id: "1" })]);
    expect(screen.getByRole("button", { name: "Add item" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Add missing items" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "History" })).toBeTruthy();
  });

  it("read-only roles get no edit controls", () => {
    view([item({ id: "1", status: "done" })], false);
    expect(screen.queryByRole("button", { name: "Add item" })).toBeNull();
    expect(screen.queryByLabelText(/Status of/)).toBeNull();
    expect(screen.getByText("Done")).toBeTruthy();
  });

  it("humanises the due date and marks overdue items", () => {
    view([item({ id: "1", bucket: "overdue", due_date: "2026-12-03" })]);
    const due = screen.getByText(/^Due /);
    expect(due.textContent).not.toContain("2026-12-03");
    expect(due.textContent).toMatch(/Dec/);
    expect(due.className).toContain("text-danger");
  });

  it("history reads in words: who, when, status labels, humanised kind", () => {
    const at = new Date(Date.now() - 3 * 3600_000).toISOString();
    view([item({ id: "1", history: [
      { id: "h1", kind: "status", from_value: "pending", to_value: "done", at, actor: { id: "u", name: "Raghav" } },
      { id: "h2", kind: "weird_kind", from_value: "a_b", to_value: "c_d", at, source: "alert" },
    ] as never })]);
    fireEvent.click(screen.getByRole("button", { name: "History" }));
    const list = screen.getByLabelText("History of Task 1");
    expect(within(list).getByText("Status")).toBeTruthy();
    expect(list.textContent).toContain("To do to Done");
    expect(list.textContent).toContain("Raghav");
    expect(list.textContent).toContain("Weird kind");
    expect(list.textContent).toContain("A b to C d");
    expect(list.textContent).toContain("The CRM");
    expect(list.textContent).toMatch(/hours? ago/);
  });
});

describe("add item form", () => {
  const form = () => render(<QueryClientProvider client={new QueryClient()}><AddChecklistItemForm eventId="e1" onAdded={() => undefined} onCancel={() => undefined} /></QueryClientProvider>);

  it("has a visible label on every field and is one column at narrow width", () => {
    const { container } = form();
    for (const name of ["What needs doing", "Stage", "Group (optional)", "Owner", "Due date"]) expect(screen.getByLabelText(name)).toBeTruthy();
    const f = container.querySelector("form") as HTMLElement;
    expect(f.className).toContain("grid-cols-1");
    expect(f.className).not.toContain("sm:grid-cols-3");
    expect(screen.getByRole("button", { name: "Add item" }).className).toContain("w-full");
    expect(screen.getByRole("button", { name: "Cancel" }).className).toContain("w-full");
  });

  it("still sends the same payload", async () => {
    add.mockResolvedValue({});
    form();
    fireEvent.change(screen.getByLabelText("What needs doing"), { target: { value: " Print banners " } });
    fireEvent.change(screen.getByLabelText("Stage"), { target: { value: "Approved" } });
    fireEvent.change(screen.getByLabelText("Group (optional)"), { target: { value: "Booth" } });
    fireEvent.change(screen.getByLabelText("Owner"), { target: { value: "u1" } });
    fireEvent.change(screen.getByLabelText("Due date"), { target: { value: "2026-12-01" } });
    fireEvent.click(screen.getByLabelText(/Required/));
    fireEvent.click(screen.getByRole("button", { name: "Add item" }));
    await vi.waitFor(() => expect(add).toHaveBeenCalledWith("e1", { stage: "Approved", label: "Print banners", required: true, group: "Booth", owner_id: "u1", due_date: "2026-12-01" }));
  });

  it("the owner select shows No owner by default and the team by name", () => {
    form();
    const select = screen.getByLabelText("Owner") as HTMLSelectElement;
    expect(select.selectedOptions[0]?.textContent).toBe("No owner");
    expect([...select.options].map((o) => o.textContent)).toContain("Bhavya Chandrasekharan");
  });
});
