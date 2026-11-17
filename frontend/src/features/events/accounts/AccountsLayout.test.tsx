import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AccountsTab } from "./AccountsTab";
import { EventAccountsTable, PAGE_SIZE } from "./EventAccountsTable";
import { ImportAccountsDialog } from "./ImportAccountsDialog";
import { crmState, matchLabel } from "./format";
import { ReviewQueue } from "./ReviewQueue";
import { SequenceStartDialog } from "./SequenceStartDialog";

const api = vi.hoisted(() => ({
  accounts: {} as Record<string, unknown>,
  booth: {} as Record<string, unknown>,
  passes: {} as Record<string, unknown>,
  review: vi.fn(),
  book: vi.fn(async () => ({})),
  preview: vi.fn(),
  importPreview: vi.fn(),
  sequences: [] as unknown[],
}));
vi.mock("@/shared/api/generated/event-accounts/event-accounts", () => ({
  getListEventAccountsQueryKey: (id: string) => ["accounts", id],
  getGetEventBoothQueryKey: (id: string) => ["booth", id],
  getGetEventAccountReviewQueryKey: (id: string) => ["review", id],
  useListEventAccounts: () => ({ data: api.accounts, isLoading: false, isError: false }),
  useGetEventBooth: () => ({ data: api.booth, isLoading: false, isError: false }),
  useGetEventAccountReview: () => ({ data: api.review(), isLoading: false, isError: false }),
  useGetEventAccountReviewDetail: () => ({ data: undefined, isLoading: true, isError: false }),
  useApproveEventAccount: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useIgnoreEventAccount: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useReopenEventAccount: () => ({ mutateAsync: vi.fn(), isPending: false }),
  matchEventAccount: vi.fn(),
  setEventAccountOwners: vi.fn(),
  addEventBoothTime: vi.fn(),
  bookEventBoothTime: api.book,
  confirmEventBoothMeeting: vi.fn(),
  previewEventSequence: api.preview,
  previewMyEventSequence: api.preview,
  startEventSequence: vi.fn(),
  startMyEventSequence: vi.fn(),
  previewEventAccountImport: api.importPreview,
  commitEventAccountImport: vi.fn(),
}));
vi.mock("@/shared/api/generated/event-passes/event-passes", () => ({
  useListEventPasses: () => ({ data: api.passes, isLoading: false, isError: false }),
  getListEventPassesQueryKey: () => ["passes"],
  setEventPassesIncluded: vi.fn(), approveEventPass: vi.fn(), arrangeEventPass: vi.fn(), confirmEventPass: vi.fn(), declineEventPass: vi.fn(), nominateEventPass: vi.fn(),
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Ada Lovelace" }, { id: "u2", name: "Grace Hopper" }] }) }));
vi.mock("@/shared/api/generated/sequences/sequences", () => ({ useListSequences: () => ({ data: api.sequences }) }));
vi.mock("@/features/accounts/AccountTimeline", () => ({ AccountTimeline: () => <div>Timeline</div> }));
vi.mock("./NewCompaniesPanel", () => ({ NewCompaniesPanel: () => <div>New companies panel</div> }));

const LONG_OWNER = "Jonathan Alexander Featherstonehaugh-Montgomery";
const row = (n: number, fields: object = {}) => ({
  id: `r${n}`, name: `Northwind Global Industrial Logistics and Freight Holdings ${n}`, domain: `n${n}.com`, group: "new_to_beacon", crm_group: "new_to_beacon", match_kind: "domain", matched: true, account_id: `a${n}`,
  attending: true, owner_set_here: false, source: "import", unowned: false, ae: { id: "u1", name: "Ada Lovelace" }, sdr: null, status: null, ...fields,
});
const accounts = (items: object[], fields: object = {}) => ({
  event_id: "e1", items, total: items.length, by_group: { new_to_beacon: items.length }, unowned: 0, can_edit: true, pending_review: 2, ignored: 1, ...fields,
});
const booth = (fields: object = {}) => ({ event_id: "e1", can_edit: true, unconfirmed: 1, items: [
  { id: "b1", event_id: "e1", starts_at: "2026-12-02T10:00:00Z", ends_at: "2026-12-02T10:30:00Z", open: true, confirmed: false, host: { id: "u1", name: "Ada Lovelace" } },
  { id: "b2", event_id: "e1", starts_at: "2026-12-02T11:00:00Z", ends_at: "2026-12-02T11:30:00Z", open: true, confirmed: false, host: null },
], ...fields });
const passes = (fields: object = {}) => ({ event_id: "e1", included: 6, used: 5, left: 1, items: [], can_nominate: true, can_arrange: true, can_set_included: false, suggestions: [], ...fields });
const wrap = (node: React.ReactNode) => render(<MemoryRouter><QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider></MemoryRouter>);

beforeEach(() => {
  window.localStorage.clear();
  Element.prototype.scrollIntoView = vi.fn();
  api.accounts = accounts([row(1), row(2, { ae: { id: "gone", name: LONG_OWNER } })]);
  api.booth = booth();
  api.passes = passes();
  api.sequences = [{ id: "s1", name: "Tradeshow follow-up: existing customers and partners", reviewed: true, closed_to_new: false }];
  api.review.mockReset();
  api.review.mockReturnValue({ event_id: "e1", state: "pending", can_approve: false, pending: 1, ignored: 0, approved: 0, by_group: { new_to_beacon: 1 }, items: [{ id: "q1", name: "Northwind Global Industrial Logistics and Freight Holdings", domain: "nw.com", matched: false, group: "new_to_beacon", review_state: "pending" }] });
});

describe("the Accounts tab sections", () => {
  it("lists every section in a jump bar, Booth and Passes included, with counts", () => {
    wrap(<AccountsTab eventId="e1" />);
    const bar = screen.getByRole("navigation", { name: "Accounts sections" });
    for (const name of ["Event list", "To review", "Ignored", "Booth schedule", "Passes"]) expect(within(bar).getByText(name)).toBeInTheDocument();
    // the headers carry the titles and counts
    expect(screen.getByRole("heading", { name: /Booth schedule/ })).toHaveTextContent("2 times");
    expect(screen.getByRole("heading", { name: /Booth schedule/ })).toHaveTextContent("1 to confirm");
    expect(screen.getByRole("heading", { name: /Passes/ })).toHaveTextContent("5 of 6 used");
    expect(screen.getByRole("heading", { name: /To review/ })).toHaveTextContent("2 waiting");
  });

  it("jumps to a section, and opens it when it was folded", () => {
    wrap(<AccountsTab eventId="e1" />);
    const ignored = document.getElementById("accounts-ignored-body")!;
    expect(ignored.hidden).toBe(true);
    fireEvent.click(within(screen.getByRole("navigation", { name: "Accounts sections" })).getByText("Ignored"));
    expect(ignored.hidden).toBe(false);
    fireEvent.click(within(screen.getByRole("navigation", { name: "Accounts sections" })).getByText("Passes"));
    return waitFor(() => expect(Element.prototype.scrollIntoView).toHaveBeenCalled());
  });

  it("folds a section away and keeps its heading and count", () => {
    wrap(<AccountsTab eventId="e1" />);
    const header = screen.getByRole("heading", { name: /Passes/ });
    fireEvent.click(within(header).getByRole("button"));
    expect(document.getElementById("accounts-passes-body")!.hidden).toBe(true);
    expect(screen.getByRole("heading", { name: /Passes/ })).toHaveTextContent("5 of 6 used");
    expect(JSON.parse(window.localStorage.getItem("events.accounts.collapsed")!)).toContain("passes");
  });

  it("keeps Booth and Passes reachable in the review views: every action is still there", () => {
    wrap(<AccountsTab eventId="e1" />);
    expect(screen.getByRole("button", { name: "Add time" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Nominate" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Review Northwind Global Industrial Logistics and Freight Holdings" })).toBeInTheDocument();
  });

  it("always shows the Ignored section, with 0 and an empty state, folded at first", () => {
    api.accounts = accounts([row(1)], { ignored: 0 });
    api.review.mockReturnValue({ event_id: "e1", state: "ignored", can_approve: false, pending: 0, ignored: 0, approved: 0, by_group: {}, items: [] });
    wrap(<AccountsTab eventId="e1" />);
    expect(within(screen.getByRole("navigation", { name: "Accounts sections" })).getByText("Ignored 0")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Ignored/ })).toHaveTextContent("0 ignored");
    expect(document.getElementById("accounts-ignored-body")!.hidden).toBe(true);
    expect(screen.getAllByText("Nothing ignored yet").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Accounts you ignore, with your comment, appear here.").length).toBeGreaterThan(0);
  });
});

describe("the account list", () => {
  it("is a card list below lg and a grid row from lg, with no fixed-width scroll box", () => {
    wrap(<EventAccountsTable eventId="e1" />);
    const table = screen.getByRole("table");
    expect(table.className).not.toMatch(/overflow-x-auto|min-w-\[720px\]/);
    const first = screen.getAllByRole("row")[1];
    expect(first.className).toMatch(/flex-col/);
    expect(first.className).toMatch(/lg:grid-cols-/);
  });

  it("shows an owner who left in full, visibly, and says so", () => {
    wrap(<EventAccountsTable eventId="e1" />);
    const select = screen.getByLabelText(/AE for Northwind Global Industrial Logistics and Freight Holdings 2/) as HTMLSelectElement;
    expect(select.selectedOptions[0].textContent).toBe(LONG_OWNER);
    expect(select.selectedOptions[0].disabled).toBe(true);
    expect(screen.getByText(`${LONG_OWNER} is no longer on the team`)).toBeInTheDocument();
    expect(select.className).toMatch(/min-w-\[14rem\]/);
  });

  it("prints a long owner name in full under the picker for a read-only user too", () => {
    api.accounts = accounts([row(1, { ae: { id: "u1", name: LONG_OWNER } })], { can_edit: false });
    wrap(<EventAccountsTable eventId="e1" />);
    expect(screen.getByText(LONG_OWNER)).toHaveClass("break-words");
  });

  it("shows flagged CRM states as badges and says how a company matched", () => {
    api.accounts = accounts([row(1, { status: "do_not_contact", match_kind: "near" }), row(2, { status: "in_sequence" })]);
    wrap(<EventAccountsTable eventId="e1" />);
    expect(screen.getByText("Do not contact")).toBeInTheDocument();
    expect(screen.getByText("In sequence")).toBeInTheDocument();
    expect(screen.getByText("Possible match: confirm")).toBeInTheDocument();
    expect(crmState({ status: "partner_only" }).tone).toBe("danger");
    expect(crmState({ deal_stage: "proposal_sent", deal_owner: { name: "Ada" } })).toMatchObject({ label: "Deal at proposal sent", detail: "Owner Ada" });
    expect(matchLabel("domain")).toBe("Matched by domain");
  });

  it("shows the first page and the rest on Show more", () => {
    api.accounts = accounts(Array.from({ length: PAGE_SIZE + 10 }, (_, i) => row(i + 1)));
    wrap(<EventAccountsTable eventId="e1" />);
    expect(screen.getAllByRole("row")).toHaveLength(PAGE_SIZE + 1);
    fireEvent.click(screen.getByRole("button", { name: "Show 10 more" }));
    expect(screen.getAllByRole("row")).toHaveLength(PAGE_SIZE + 10 + 1);
  });

  it("says why Start sequence is greyed out", () => {
    wrap(<EventAccountsTable eventId="e1" />);
    expect(screen.getByRole("button", { name: "Start sequence for a group" })).toBeDisabled();
    expect(screen.getByText("Pick a group above first.")).toBeInTheDocument();
  });

  it("wraps the Same as link instead of centring it", () => {
    api.accounts = accounts([row(1, { matched: false, suggested_id: "a9", suggested_name: "Northwind Global Industrial Logistics Ltd" })]);
    wrap(<EventAccountsTable eventId="e1" />);
    expect(screen.getByRole("button", { name: /Same as Northwind Global Industrial Logistics Ltd/ })).toHaveClass("text-left", "block", "break-words");
  });
});

describe("booth and passes layout", () => {
  it("uses no fixed widths that overflow a phone and gives each open time its own account choice", async () => {
    api.accounts = accounts([row(1), row(2)]);
    wrap(<AccountsTab eventId="e1" />);
    const section = document.getElementById("accounts-booth")!;
    expect(section.innerHTML).not.toMatch(/\bw-(44|28|56)\b/);
    const passesSection = document.getElementById("accounts-passes")!;
    expect(passesSection.innerHTML).not.toMatch(/\bw-(44|28|56)\b/);
    const selects = within(section).getAllByLabelText("Account to book") as HTMLSelectElement[];
    fireEvent.change(selects[0], { target: { value: "a1" } });
    expect(selects[0].value).toBe("a1");
    expect(selects[1].value).toBe("");
    fireEvent.click(within(section).getAllByRole("button", { name: "Book meeting" })[1]);
    await waitFor(() => expect(api.book).toHaveBeenCalledWith("e1", "b2", { account_id: null }));
  });

  it("shows booth times as readable dates, not 11/10/2026", () => {
    wrap(<AccountsTab eventId="e1" />);
    const section = document.getElementById("accounts-booth")!;
    expect(section.textContent).not.toMatch(/\d{1,2}\/\d{1,2}\/\d{2,4}/);
    expect(section.textContent).toMatch(/Dec/);
  });

  it("shows pass history dates in words", () => {
    api.passes = passes({ items: [{ id: "p1", person: "Dana Reed", company_name: "Acme", state: "nominated", sponsored: false, can_approve: false, history: [{ state: "nominated", actor: { id: "u1", name: "Ada" }, at: "2026-11-10T09:00:00Z" }] }] });
    wrap(<AccountsTab eventId="e1" />);
    const section = document.getElementById("accounts-passes")!;
    expect(section.textContent).toMatch(/Nominated by Ada, (Nov 10, 2026|10 Nov 2026)/);
  });
});

describe("the review queue and dialogs", () => {
  it("wraps company names instead of cutting them and puts the badge on its own line", () => {
    wrap(<ReviewQueue eventId="e1" state="pending" />);
    const name = screen.getByText("Northwind Global Industrial Logistics and Freight Holdings");
    expect(name).toHaveClass("break-words");
    expect(name.className).not.toMatch(/truncate/);
    expect(name.parentElement).toContainElement(screen.getByText("Link the account first"));
  });

  it("prints the chosen sequence in full and folds the lists without inner scroll boxes", async () => {
    api.preview.mockResolvedValue({
      group: "new_to_beacon", sequence_id: "s1", counts: { people: 2, will_start: 1, left_out: 1, accounts: 1 },
      people: [
        { prospect_id: "p1", name: "Gia", title: null, account_id: "a", account_name: "Good Co", status: "will_start", reason: null, flags: [] },
        { prospect_id: "p2", name: "Dan", title: null, account_id: "a", account_name: "Dnd Co", status: "left_out", reason: "Do not contact.", flags: [] },
      ],
    });
    wrap(<SequenceStartDialog eventId="e1" group="new_to_beacon" open onClose={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Sequence"), { target: { value: "s1" } });
    await screen.findByText("Left out (1)");
    expect(screen.getByText("Tradeshow follow-up: existing customers and partners", { selector: "p" })).toBeInTheDocument();
    expect(document.body.innerHTML).not.toMatch(/max-h-40/);
    fireEvent.click(screen.getByRole("button", { name: /Left out \(1\)/ }));
    expect(screen.getByText("Do not contact.").closest("ul")!.hidden).toBe(true);
  });

  it("shows import counts as a list, each line stacked, with a plain match label and one switch label", async () => {
    api.importPreview.mockResolvedValue({
      rows: 2, matched: 1, unmatched: 1, suggested: 1, already_on_event: 0, repeats: 0, empty: 0, unowned: 1, will_add: 2, excluded_do_not_contact: 0, by_group: { new_to_beacon: 2 },
      lines: [
        { row: 1, company: "Northwind", domain: "nw.com", account_name: "Northwind Global Industrial Logistics and Freight Holdings", outcome: "match", match_kind: "domain", group: "new_to_beacon", ae: { id: "u1", name: "Ada Lovelace" } },
        { row: 2, company: "A", domain: "a.com", outcome: "none", match_kind: "none", group: "new_to_beacon" },
      ],
    });
    wrap(<ImportAccountsDialog eventId="e1" open onClose={vi.fn()} />);
    fireEvent.change(screen.getByPlaceholderText(/Company,Domain/), { target: { value: "Company,Domain\nNorthwind,nw.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    await screen.findByText("Matched by domain");
    expect(document.querySelector("dl")).not.toBeNull();
    expect(screen.getByText("Northwind Global Industrial Logistics and Freight Holdings")).toHaveClass("break-words");
    expect(screen.getByText("Matched by domain").closest("ul")!.innerHTML).not.toMatch(/w-28/);
    expect(screen.getByText("Ada Lovelace").className).not.toMatch(/truncate/);
    expect(screen.getByText("Choose a file")).toBeInTheDocument();
    expect(screen.queryByText("They aren't going")).toBeNull();
  });
});
