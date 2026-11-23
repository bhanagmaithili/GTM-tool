import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { EventAccountsTable } from "./EventAccountsTable";

const api = vi.hoisted(() => ({ accounts: {} as Record<string, unknown>, owners: vi.fn(async () => undefined), naf: vi.fn(async () => ({ changed: 1, prospects_rejected: 2, skipped: [] })), me: {} as Record<string, unknown> }));
vi.mock("@/shared/api/generated/event-accounts/event-accounts", () => ({
  getListEventAccountsQueryKey: (id: string) => ["accounts", id],
  useListEventAccounts: () => ({ data: api.accounts, isLoading: false, isError: false }),
  setEventAccountOwners: api.owners,
  matchEventAccount: vi.fn(),
  rankEventNotAttending: vi.fn(),
  previewEventSequence: vi.fn(), startEventSequence: vi.fn(), previewMyEventSequence: vi.fn(), startMyEventSequence: vi.fn(),
  previewEventAccountImport: vi.fn(), commitEventAccountImport: vi.fn(),
}));
vi.mock("@/shared/api/generated/accounts/accounts", () => ({ markAccountsNotAFit: api.naf }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "ae1", name: "Ada Lovelace", role: "ae" }, { id: "sdr1", name: "Sam Rivers", role: "sdr" }] }) }));
vi.mock("@/shared/api/generated/sequences/sequences", () => ({ useListSequences: () => ({ data: [] }) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: api.me }), useCan: () => false }));
vi.mock("../SlotRun", () => ({ SlotButton: () => null }));

const ada = { id: "ae1", name: "Ada Lovelace" };
const sam = { id: "sdr1", name: "Sam Rivers" };
const row = (n: number, fields: object = {}) => ({
  id: `r${n}`, name: `Company ${n}`, domain: `c${n}.com`, group: "already_prospected", crm_group: "already_prospected", match_kind: "domain", matched: true, account_id: `a${n}`,
  attending: true, owner_set_here: false, source: "import", unowned: false, ae: null, sdr: null, status: null, ...fields,
});
const listed = (items: object[]) => ({ event_id: "e1", items, total: items.length, by_group: { already_prospected: items.length }, unowned: 0, can_edit: true, pending_review: 0, ignored: 0 });
const names = () => screen.getAllByRole("row").map((r) => within(r).queryByText(/^Company \d$/)?.textContent).filter(Boolean);
const wrap = () => render(<MemoryRouter><QueryClientProvider client={new QueryClient()}><EventAccountsTable eventId="e1" /></QueryClientProvider></MemoryRouter>);
const pick = (filter: string, option: string) => {
  fireEvent.click(screen.getByRole("button", { name: new RegExp(`^${filter}`) }));
  fireEvent.click(screen.getByRole("menuitemcheckbox", { name: new RegExp(`^${option}`) }));
};

beforeEach(() => {
  api.owners.mockClear();
  api.naf.mockClear();
  api.me = { is_admin: true, view_only: false, capabilities: [] };
  api.accounts = listed([
    row(1, { ae: ada, sdr: sam, status: "in_progress" }),
    row(2, { ae: ada }),
    row(3, { sdr: sam, status: "in_progress" }),
    row(4),
  ]);
});

describe("filtering the event's companies by owner and status", () => {
  it("has AE and SDR filters, each with an Unassigned choice", () => {
    wrap();
    pick("AE", "Unassigned");
    expect(names()).toEqual(["Company 3", "Company 4"]);
    pick("SDR", "Unassigned");
    expect(names()).toEqual(["Company 4"]);
  });

  it("narrows to one person's companies, and by status", () => {
    wrap();
    pick("SDR", "Sam Rivers");
    expect(names()).toEqual(["Company 1", "Company 3"]);
    pick("Status", "In progress");
    expect(names()).toEqual(["Company 1", "Company 3"]);
    pick("AE", "Ada Lovelace");
    expect(names()).toEqual(["Company 1"]);
  });

  it("says when nothing matches", () => {
    wrap();
    pick("Status", "No status");
    pick("AE", "Ada Lovelace");
    pick("SDR", "Sam Rivers");
    expect(screen.getByText("No accounts match these filters")).toBeInTheDocument();
  });
});

describe("bulk assigning", () => {
  it("assigns the ticked companies with the row picker's own endpoint, only those on screen", async () => {
    wrap();
    pick("AE", "Unassigned");
    fireEvent.click(screen.getByRole("checkbox", { name: "Tick Company 3" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Tick Company 4" }));
    fireEvent.click(screen.getByRole("button", { name: "Assign AE" }));
    fireEvent.click(await screen.findByRole("button", { name: /Ada Lovelace/ }));
    await waitFor(() => expect(api.owners).toHaveBeenCalledTimes(2));
    expect(api.owners).toHaveBeenCalledWith("e1", "r3", { set_ae: true, ae_id: "ae1" });
    expect(api.owners).toHaveBeenCalledWith("e1", "r4", { set_ae: true, ae_id: "ae1" });
  });

  it("ticks everything the filters match with one box", () => {
    wrap();
    pick("SDR", "Unassigned");
    fireEvent.click(screen.getByRole("checkbox", { name: "Tick all 2 that match the filters" }));
    expect(screen.getByText("2 ticked")).toBeInTheDocument();
  });
});

describe("Not a fit from the row", () => {
  it("asks for a reason, then marks only the status through the one Not a fit that exists", async () => {
    wrap();
    fireEvent.change(screen.getByRole("combobox", { name: "Status for Company 1" }), { target: { value: "not_a_fit" } });
    const reason = await screen.findByPlaceholderText(/too big, partner-led/);
    fireEvent.change(reason, { target: { value: "No services team at all" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Not a fit" }).slice(-1)[0]);
    await waitFor(() => expect(api.naf).toHaveBeenCalledWith({ ids: ["a1"], reason: "No services team at all" }));
    // Nothing else is asked of the server: no owner change, no campaign call.
    expect(api.owners).not.toHaveBeenCalled();
  });

  it("is only for admins and Annie, and only for a company not yet Not a fit", () => {
    api.accounts = listed([row(1), row(2, { status: "not_a_fit" }), row(3, { matched: false, account_id: null })]);
    wrap();
    expect(screen.getByRole("combobox", { name: "Status for Company 1" })).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Status for Company 2" })).toBeNull();
    expect(screen.queryByRole("combobox", { name: "Status for Company 3" })).toBeNull();
  });

  it("is not offered to a rep", () => {
    api.me = { is_admin: false, view_only: false, capabilities: [] };
    wrap();
    expect(screen.queryByRole("combobox", { name: "Status for Company 1" })).toBeNull();
  });
});
