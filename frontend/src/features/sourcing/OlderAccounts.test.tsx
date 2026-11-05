import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { OlderAccount } from "@/shared/api/generated/model";
import { OlderAccounts } from "./OlderAccounts";

const state = vi.hoisted(() => ({
  rows: [] as OlderAccount[],
  approve: vi.fn(),
  notNow: vi.fn(),
  drop: vi.fn(),
  invalidate: vi.fn(),
  download: vi.fn(),
  toastSuccess: vi.fn(),
  toastInfo: vi.fn(),
  toastError: vi.fn(),
}));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: state.invalidate }) }));
vi.mock("@/shared/api/generated/migration/migration", () => ({
  useListOlderAccounts: () => ({ isLoading: false, error: null, data: { items: state.rows } }),
  approveOlderAccounts: state.approve,
  olderAccountNotNow: state.notNow,
  dropOlderAccount: state.drop,
  getListOlderAccountsQueryKey: () => ["/api/v2/migration/older-accounts"],
}));
vi.mock("@/shared/lib/csv", async (load) => ({ ...(await load<object>()), downloadCsv: state.download }));
vi.mock("@/shared/ui", async (load) => ({ ...(await load<object>()), toast: { success: state.toastSuccess, info: state.toastInfo, error: state.toastError } }));

const account = (fields: Partial<OlderAccount> = {}): OlderAccount => ({
  company_id: "a1", company: "Northwind Payroll", domain: "northwind.example", ae: "Sam Rivera", sdr: "Lee Park", recent_date: "2026-06-01", status: "older_review", revisit_on: null, mode: "fill",
  contacts: 2, missing_emails: 1, missing_phones: 2, missing_linkedin: 0, last_activity_at: null, deals: [], intent_score: null, intent_checked_at: null, high_intent: false, intent_title: null, signals: [], ...fields,
}); // prettier-ignore

function show() {
  return render(
    <MemoryRouter>
      <OlderAccounts />
    </MemoryRouter>,
  );
}

describe("OlderAccounts", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    state.rows = [
      account({ company_id: "hot", company: "Hot Co", high_intent: true, intent_title: "Hiring a head of services", signals: ["Opened a services team"], intent_score: 40, intent_checked_at: "2026-10-31T10:00:00Z", deals: [{ name: "Inbound", stage: "new_stage_18" }] }),
      account({ company_id: "later", company: "Later Co", status: "not_now", revisit_on: "2026-12-01", ae: null, sdr: null, recent_date: null }),
    ];
    state.approve.mockResolvedValue({ approved: 1, nothing_to_do: 0 });
    state.notNow.mockResolvedValue(undefined);
    state.drop.mockResolvedValue(undefined);
    state.download.mockResolvedValue(true);
  });

  it("shows what Annie needs to decide, in the order the server gives", () => {
    show();
    const rows = screen.getAllByRole("listitem").filter((item) => item.querySelector('input[type="checkbox"]'));
    expect(within(rows[0]).getByText("Hot Co")).toBeInTheDocument();
    expect(within(rows[0]).getByText("High intent")).toBeInTheDocument();
    expect(within(rows[0]).getByText("Hiring a head of services")).toBeInTheDocument();
    expect(within(rows[0]).getByText("Opened a services team")).toBeInTheDocument();
    expect(within(rows[0]).getByText("AE Sam Rivera, SDR Lee Park")).toBeInTheDocument();
    expect(within(rows[0]).getByText("2 contacts: 1 no email, 2 no phone")).toBeInTheDocument();
    expect(within(rows[0]).getByText("Inbound (Marketing lead)")).toBeInTheDocument();
    expect(within(rows[0]).getByText(/^Score 40, checked/)).toBeInTheDocument();
    expect(within(rows[1]).getByText(/^Not now, revisit/)).toBeInTheDocument();
    expect(within(rows[1]).getByText("No rep")).toBeInTheDocument();
    expect(within(rows[1]).getByText("No date")).toBeInTheDocument();
    expect(within(rows[1]).getByText("Not checked yet")).toBeInTheDocument();
  });

  it("narrows by search, by rep and to high intent, and says how many", () => {
    show();
    expect(screen.getByText("2 of 2")).toBeInTheDocument();
    fireEvent.change(screen.getByRole("combobox", { name: "Rep" }), { target: { value: "Lee Park" } });
    expect(screen.getByText("1 of 2")).toBeInTheDocument();
    expect(screen.getByText("Hot Co")).toBeInTheDocument();
    expect(screen.queryByText("Later Co")).toBeNull();
    fireEvent.change(screen.getByRole("combobox", { name: "Rep" }), { target: { value: "__none__" } });
    expect(screen.getByText("Later Co")).toBeInTheDocument();
    expect(screen.queryByText("Hot Co")).toBeNull();
    fireEvent.change(screen.getByRole("combobox", { name: "Rep" }), { target: { value: "" } });
    fireEvent.click(screen.getByRole("switch", { name: "High intent only" }));
    expect(screen.getByText("Hot Co")).toBeInTheDocument();
    expect(screen.queryByText("Later Co")).toBeNull();
  });

  it("searches by company or domain, and clears when nothing matches", () => {
    show();
    fireEvent.change(screen.getByLabelText("Search older accounts"), { target: { value: "later" } });
    expect(screen.getByText("Later Co")).toBeInTheDocument();
    expect(screen.queryByText("Hot Co")).toBeNull();
    fireEvent.change(screen.getByLabelText("Search older accounts"), { target: { value: "nobody" } });
    expect(screen.getByText("No older accounts match")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(screen.getByText("2 of 2")).toBeInTheDocument();
  });

  it("approves and exports only what's on screen, so a filter can't leave a hidden account in the batch", async () => {
    show();
    fireEvent.click(screen.getByLabelText("All 2"));
    fireEvent.click(screen.getByRole("switch", { name: "High intent only" }));
    fireEvent.click(screen.getByRole("button", { name: "Approve selected (1)" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(state.approve).toHaveBeenCalledWith({ company_ids: ["hot"] }));
  });

  it("approves one, and says when there's nothing to run", async () => {
    state.approve.mockResolvedValue({ approved: 0, nothing_to_do: 1 });
    show();
    fireEvent.click(screen.getAllByRole("button", { name: "Approve" })[0]);
    await waitFor(() => expect(state.approve).toHaveBeenCalledWith({ company_ids: ["hot"] }));
    await waitFor(() => expect(state.toastInfo).toHaveBeenCalledWith("One has nothing missing, so there's nothing to run. It's in the Account Backlog to assign."));
    expect(state.invalidate).toHaveBeenCalled();
  });

  it("approves in bulk only after saying what that does", async () => {
    state.approve.mockResolvedValue({ approved: 2, nothing_to_do: 0 });
    show();
    fireEvent.click(screen.getByLabelText("All 2"));
    fireEvent.click(screen.getByRole("button", { name: "Approve selected (2)" }));
    expect(state.approve).not.toHaveBeenCalled();
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/normal prospecting/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(state.approve).toHaveBeenCalledWith({ company_ids: ["hot", "later"] }));
    await waitFor(() => expect(state.toastSuccess).toHaveBeenCalledWith('2 approved. They\'re in the Account Backlog as "Prospecting underway": pick the AE and SDR there, and they go to them when prospecting finishes.'));
  });

  it("sets Not now with a date", async () => {
    show();
    fireEvent.click(screen.getAllByRole("button", { name: "Not now" })[0]);
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Revisit on"), { target: { value: "2027-01-15" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Set date" }));
    await waitFor(() => expect(state.notNow).toHaveBeenCalledWith("hot", { on: "2027-01-15" }));
  });

  it("drops only after saying whose list it comes off", async () => {
    show();
    fireEvent.click(screen.getAllByRole("button", { name: "Drop" })[0]);
    expect(state.drop).not.toHaveBeenCalled();
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/AE Sam Rivera, SDR Lee Park/)).toBeInTheDocument();
    expect(within(dialog).getByText(/stays in the CRM/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Drop" }));
    await waitFor(() => expect(state.drop).toHaveBeenCalledWith("hot"));
  });

  it("exports the view", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Export" }));
    await waitFor(() => expect(state.download).toHaveBeenCalledTimes(1));
    const [filename, csv] = state.download.mock.calls[0] as [string, string];
    expect(filename).toMatch(/^older-accounts/);
    expect(csv).toContain("Hot Co");
    expect(csv).toContain("Inbound (Marketing lead)");
    expect(csv).toContain("Later Co");
  });

  it("says so when nothing's waiting", () => {
    state.rows = [];
    show();
    expect(screen.getByText("No older accounts to review")).toBeInTheDocument();
  });
});
