import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SpendLinesPanel } from "./SpendLinesPanel";
import { totalsText } from "./spendLines";

const api = vi.hoisted(() => ({ add: vi.fn(), change: vi.fn(), remove: vi.fn() }));
vi.mock("@/shared/api/generated/events/events", async (load) => ({ ...(await load<object>()), addEventSpendLine: api.add, changeEventSpendLine: api.change, removeEventSpendLine: api.remove }));

const data = (fields: object = {}) => ({
  can_edit: true,
  lines: [
    { id: "l1", description: "Booth frame", category: "Booth", amount: "1200.50", currency: "USD", vendor: "Acme", spent_on: "2026-12-01", approval_id: "a1", approval_label: "Stand $500 (approved)" },
    { id: "l2", description: "Hotel", category: null, amount: "800.00", currency: "GBP", vendor: null, spent_on: null, approval_id: null, approval_label: null },
  ],
  totals: [{ currency: "GBP", amount_cents: 80000 }, { currency: "USD", amount_cents: 120050 }],
  categories: ["Booth", "Travel"], approvals: [{ id: "a1", label: "Stand $500 (approved)" }],
  history: [{ id: "h1", kind: "added", text: "Added Hotel: GBP 800.00", by: { id: "u1", name: "Sam" }, at: "2026-11-16T09:00:00Z" }],
  ...fields,
});
const show = (value = data()) => render(<QueryClientProvider client={new QueryClient()}><SpendLinesPanel eventId="e1" data={value as never} /></QueryClientProvider>);

beforeEach(() => { api.add.mockReset(); api.change.mockReset(); api.remove.mockReset(); });

describe("the event's Spend section", () => {
  it("shows both lines with their currencies and one total per currency, never summed", () => {
    show();
    const totals = screen.getByRole("list", { name: "Totals per currency" });
    expect(within(totals).getByText("GBP 800")).toBeInTheDocument();
    expect(within(totals).getByText("USD 1,200.50")).toBeInTheDocument();
    expect(within(totals).getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByText("Booth frame")).toBeInTheDocument();
    expect(screen.getByText(/Request: Stand \$500 \(approved\)/)).toBeInTheDocument();
    expect(screen.getByText(/History \(1\)/)).toBeInTheDocument();
  });

  it("adds a line in any three-letter currency and takes the server's answer", async () => {
    api.add.mockResolvedValue(data({ lines: [] }));
    show();
    await userEvent.click(screen.getByRole("button", { name: "Add a spend line" }));
    const form = screen.getByRole("form", { name: "New spend line" });
    await userEvent.type(within(form).getByLabelText("Description"), "Taxi");
    await userEvent.type(within(form).getByLabelText("Amount"), "45.5");
    await userEvent.clear(within(form).getByLabelText("Currency"));
    await userEvent.type(within(form).getByLabelText("Currency"), "aed");
    expect(within(form).getByLabelText("Currency")).toHaveValue("AED");
    expect(within(form).getByLabelText("Approval request (optional)")).toHaveDisplayValue("Not linked to a request"); // a dropdown shows its value
    await userEvent.click(within(form).getByRole("button", { name: "Save line" }));
    expect(api.add).toHaveBeenCalledWith("e1", { description: "Taxi", amount: "45.5", currency: "AED", category: null, vendor: null, spent_on: null, approval_id: null });
  });

  it("refuses a bad currency or amount before sending", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: "Add a spend line" }));
    const form = screen.getByRole("form", { name: "New spend line" });
    await userEvent.type(within(form).getByLabelText("Description"), "Taxi");
    await userEvent.type(within(form).getByLabelText("Amount"), "0");
    await userEvent.clear(within(form).getByLabelText("Currency"));
    await userEvent.type(within(form).getByLabelText("Currency"), "US");
    await userEvent.click(within(form).getByRole("button", { name: "Save line" }));
    expect(api.add).not.toHaveBeenCalled();
    expect(screen.getByText(/Three letters/)).toBeInTheDocument();
    expect(screen.getByText(/An amount above zero/)).toBeInTheDocument();
  });

  it("edits and removes a line", async () => {
    api.change.mockResolvedValue(data());
    api.remove.mockResolvedValue(data({ lines: [] }));
    show();
    await userEvent.click(screen.getByRole("button", { name: "Edit Hotel" }));
    const form = screen.getByRole("form", { name: "Edit Hotel" });
    expect(within(form).getByLabelText("Currency")).toHaveValue("GBP");
    await userEvent.clear(within(form).getByLabelText("Amount"));
    await userEvent.type(within(form).getByLabelText("Amount"), "900");
    await userEvent.click(within(form).getByRole("button", { name: "Save line" }));
    expect(api.change).toHaveBeenCalledWith("e1", "l2", expect.objectContaining({ amount: "900", currency: "GBP", description: "Hotel" }));
    await userEvent.click(screen.getByRole("button", { name: "Remove Booth frame" }));
    expect(api.remove).toHaveBeenCalledWith("e1", "l1");
  });

  it("is read only for people who cannot edit the event", () => {
    show(data({ can_edit: false }));
    expect(screen.getByText("Booth frame")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add a spend line|Edit|Remove/ })).toBeNull();
  });

  it("writes the totals as one figure per currency", () => {
    expect(totalsText([{ currency: "GBP", amount_cents: 80000 }, { currency: "USD", amount_cents: 120050 }])).toBe("GBP 800 · USD 1,200.50");
    expect(totalsText([])).toBe("");
  });
});
