import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { BacklogOverview, BacklogPage, BacklogRow } from "@/shared/api/generated/model";
import { ApiError } from "@/shared/api/http";
import { TooltipProvider } from "@/shared/ui";
import { BacklogTab } from "./BacklogTab";

const state = vi.hoisted(() => ({ overview: null as BacklogOverview | null, page: null as BacklogPage | null, assign: vi.fn(), preview: vi.fn(), assignSdr: vi.fn(), snooze: vi.fn(), dismiss: vi.fn() }));

vi.mock("./AccountPanel", () => ({ AccountPanel: ({ accountId }: { accountId: string | null }) => (accountId ? <p>Panel for {accountId}</p> : null) }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: undefined }) }));
vi.mock("./useRefreshSourcing", () => ({ useRefreshSourcing: () => vi.fn(), reportResult: vi.fn(), reportError: vi.fn() }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "u1", name: "Ada", role: "ae" }, { id: "u2", name: "Sam", role: "sdr" }] }) }));
vi.mock("@/shared/api/generated/intent/intent", () => ({ resolveIntentAlert: vi.fn(), snoozeIntentAlert: vi.fn() }));
vi.mock("@/shared/api/legacy", () => ({ updateDeal: vi.fn() }));
vi.mock("@/shared/api/generated/sourcing/sourcing", () => ({
  useGetSourcingBacklogOverview: () => ({ data: state.overview, isLoading: false, error: null }),
  useListSourcingBacklog: () => ({ data: state.page, isLoading: false, error: null, refetch: vi.fn() }),
  assignSourcedAccounts: state.assign,
  assignSourcedAccountsSdr: state.assignSdr,
  previewBacklogMoves: state.preview,
  snoozeSourcedAccounts: state.snooze,
  dismissSourcedAccounts: state.dismiss,
}));

const account = (fields: Partial<BacklogRow> = {}): BacklogRow =>
  ({ id: "a", section: "sales", motion: "M1", domain: "acme.com", company_name: "Acme", status: "approved", tier: "B", icp_fit: 8, intent: 6, intent_trend: null, latest_signals: [], days_in_backlog: 1, suggested_ae: { id: "u1", name: "Ada" }, assigned_ae: null, high_intent: false, returning: false, contacts_ready: 0, contacts_pending: 0, contacts_thin: false, contacts_state: "waiting", ...fields }) as BacklogRow;

const overview = (fields: Partial<BacklogOverview> = {}): BacklogOverview => ({
  section: "sales", unassigned: 250, snoozed: 2, assigned: 7, dismissed: 1, floor: 200, below_floor: false,
  window: { open: false, quarter: "Q4", opens_on: "2026-12-17", closes_on: "2026-12-31" }, action_items: [], ...fields,
});

function show() {
  render(
    <MemoryRouter>
      <TooltipProvider>
        <BacklogTab section="sales" />
      </TooltipProvider>
    </MemoryRouter>,
  );
}

describe("Account Backlog", () => {
  beforeEach(() => {
    state.overview = overview();
    state.page = { items: [], total: 0, limit: 50, offset: 0 };
    state.preview.mockReset().mockResolvedValue([]);
    for (const mock of [state.assign, state.assignSdr, state.snooze, state.dismiss]) mock.mockReset().mockResolvedValue({ changed: 1, skipped: [] });
  });

  const rowOf = (name: string) => screen.getByText(name).closest("tr") as HTMLElement;

  it("assigns one account right on its row, without opening it", async () => {
    state.page = { items: [account()], total: 1, limit: 50, offset: 0 };
    show();
    fireEvent.click(within(rowOf("Acme")).getByRole("button", { name: "Assign to AE" }));
    fireEvent.click(await screen.findByText("Ada"));
    await waitFor(() => expect(state.assign).toHaveBeenCalledWith({ ids: ["a"], ae_id: "u1", assign_anyway: false }));
    expect(screen.queryByText("Panel for a")).toBeNull();
  });

  it("asks before an account moves to the other side, names what moves and what stays, and sends the confirmation and motion (A9b)", async () => {
    state.page = { items: [account()], total: 1, limit: 50, offset: 0 };
    state.preview.mockResolvedValue([
      { id: "a", company_name: "Acme", from_side: "sales", to_side: "partner", message: "Acme will move to Partnerships (it leaves Sales). Continue?", motions: ["M3", "M5"], default_motion: "M3", current_motion: "M1", people: 4, open_campaigns: 2, open_drafts: 3, open_deals: [{ id: "d", name: "Acme deal", stage: "Demo", side: "sales" }] },
    ]);
    show();
    fireEvent.click(within(rowOf("Acme")).getByRole("button", { name: "Assign to AE" }));
    fireEvent.click(await screen.findByText("Ada"));
    expect(await screen.findByText("Acme will move to Partnerships (it leaves Sales). Continue?")).toBeInTheDocument();
    expect(screen.getByText(/Open deals stay where they are: Acme deal \(Demo, Sales\)/)).toBeInTheDocument();
    expect(state.assign).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Move to Partnerships" }));
    await waitFor(() => expect(state.assign).toHaveBeenCalledWith({ ids: ["a"], ae_id: "u1", assign_anyway: false, confirm_move: true, move_motion: "M3" }));
  });

  it("assigns the suggested SDR next to Assign to AE, and shows the suggestion in its column", async () => {
    state.page = { items: [account({ suggested_sdr: { id: "u2", name: "Sam" } })], total: 1, limit: 50, offset: 0 };
    show();
    expect(within(rowOf("Acme")).getByText("Suggested: Sam")).toBeTruthy();
    fireEvent.click(within(rowOf("Acme")).getByRole("button", { name: "Assign SDR" }));
    fireEvent.click(await screen.findByRole("button", { name: "Suggested: Sam" }));
    await waitFor(() => expect(state.assignSdr).toHaveBeenCalledWith({ ids: ["a"], sdr_id: "u2" }));
  });

  it("asks before assigning an account with prospects still waiting, and Assign anyway goes ahead (spec 51.2)", async () => {
    state.page = { items: [account({ contacts_pending: 3, contacts_ready: 2, contacts_state: "done" })], total: 1, limit: 50, offset: 0 };
    state.assign.mockReset().mockRejectedValueOnce(new ApiError(409, "Conflict", "3 prospects are still waiting. Assign anyway?")).mockResolvedValue({ changed: 1, skipped: [] });
    show();
    expect(screen.getByText("3 prospects need your review")).toBeInTheDocument();
    fireEvent.click(within(rowOf("Acme")).getByRole("button", { name: "Assign to AE" }));
    fireEvent.click(await screen.findByText("Ada"));
    expect(await screen.findByText("3 prospects are still waiting. Assign anyway?")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Assign anyway" }));
    await waitFor(() => expect(state.assign).toHaveBeenLastCalledWith({ ids: ["a"], ae_id: "u1", assign_anyway: true }));
  });

  it("snoozes and dismisses one account from its row, naming it", async () => {
    state.page = { items: [account()], total: 1, limit: 50, offset: 0 };
    show();
    fireEvent.click(within(rowOf("Acme")).getByRole("button", { name: "Dismiss" }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByText("Dismiss Acme")).toBeTruthy();
    fireEvent.change(dialog.getByLabelText("Why?"), { target: { value: "Not this year" } });
    fireEvent.click(dialog.getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(state.dismiss).toHaveBeenCalledWith({ ids: ["a"], reason: "Not this year" }));
    expect(screen.queryByText("Panel for a")).toBeNull();
  });

  it("keeps bulk beside the row's own actions, and clicking the row still opens it", () => {
    state.page = { items: [account(), account({ id: "b", company_name: "Beta" })], total: 2, limit: 50, offset: 0 };
    show();
    fireEvent.click(within(rowOf("Acme")).getByRole("checkbox"));
    fireEvent.click(within(rowOf("Beta")).getByRole("checkbox"));
    expect(within(screen.getByRole("toolbar", { name: "Bulk actions" })).getByText("2 selected")).toBeTruthy();
    fireEvent.click(within(screen.getByRole("toolbar", { name: "Bulk actions" })).getByRole("button", { name: "Snooze" }));
    expect(within(screen.getByRole("dialog")).getByText("Snooze 2 accounts")).toBeTruthy();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    fireEvent.click(screen.getByText("Beta"));
    expect(screen.getByText("Panel for b")).toBeTruthy();
  });

  it("has nothing to act on once an account is assigned or dismissed", () => {
    state.page = { items: [account({ status: "assigned", assigned_ae: { id: "u1", name: "Ada" } })], total: 1, limit: 50, offset: 0 };
    show();
    fireEvent.click(screen.getByRole("radio", { name: "Assigned 7" }));
    expect(within(rowOf("Acme")).queryByRole("button", { name: "Assign to AE" })).toBeNull();
    expect(within(rowOf("Acme")).queryByRole("button", { name: "Snooze" })).toBeNull();
  });

  it("stays quiet when nothing needs attention", () => {
    show();
    expect(screen.queryByText("Needs an owner on priority")).toBeNull();
    expect(screen.queryByText(/below the floor/)).toBeNull();
    expect(screen.queryByText(/Time to assign/)).toBeNull();
    expect(screen.getByRole("radio", { name: "Unassigned 250" })).toBeTruthy();
  });

  it("puts hot accounts with no owner first, with their evidence", () => {
    state.overview = overview({
      action_items: [{ id: "a", company_name: "Hot Co", domain: "hot.com", motion: "M1", trigger: "New VP", why_now: "Started this week", evidence_url: "https://example.org/post", suggested_ae: { id: "u", name: "Ada" } }],
    });
    show();
    expect(screen.getByText(/Needs an owner on priority/)).toBeTruthy();
    expect(screen.getByText(/New VP: Started this week/).textContent).toContain("Suggested: Ada");
    expect((screen.getByRole("link", { name: "Evidence" }) as HTMLAnchorElement).href).toBe("https://example.org/post");
    expect(screen.getByRole("button", { name: "Assign to AE" })).toBeTruthy();
  });

  it("lists a hot deal nobody owns, linking to the deal", () => {
    state.overview = overview({
      action_items: [{ id: "x", kind: "deal", deal_id: "d1", alert_id: "x", company_name: "Acme - Beacon", domain: "acme.com", motion: null, trigger: "New VP", why_now: null, evidence_url: null, suggested_ae: null }],
    });
    show();
    expect((screen.getByRole("link", { name: "Acme - Beacon" }) as HTMLAnchorElement).getAttribute("href")).toBe("/deals/d1");
  });

  it("says when it's time to assign and when the backlog runs low", () => {
    state.overview = overview({ unassigned: 40, below_floor: true, window: { open: true, quarter: "Q4", opens_on: "2026-12-17", closes_on: "2026-12-31" } });
    show();
    expect(screen.getByText(/40 unassigned, below the floor of 200/)).toBeTruthy();
    expect(screen.getByText(/Time to assign the backlog/).textContent).toContain("Q4 ends");
  });

  describe("the cards above the table (Annie, 5 Nov 2026)", () => {
    const hot = (count: number) => Array.from({ length: count }, (_, at) => ({ id: `h${at}`, company_name: `Hot ${at}`, domain: `hot${at}.com`, motion: "M1", trigger: "New VP", why_now: null, evidence_url: null, suggested_ae: null }));
    const thin = (count: number) => Array.from({ length: count }, (_, at) => ({ id: `t${at}`, company_name: `Thin ${at}`, domain: `thin${at}.com`, ready: 1, pending: 0, missing: ["a champion"] }));
    beforeEach(() => window.localStorage.clear());

    it("a short list starts open, and a long one starts closed with its count showing", () => {
      state.overview = overview({ action_items: hot(2) as never, thin_accounts: thin(9) as never });
      show();
      expect(screen.getByRole("button", { name: /Needs an owner on priority/ })).toHaveAttribute("aria-expanded", "true");
      expect(screen.getByText("Hot 1")).toBeTruthy();
      const closed = screen.getByRole("button", { name: /Thin accounts/ });
      expect(closed).toHaveAttribute("aria-expanded", "false");
      expect(closed.textContent).toContain("9");
      expect(screen.queryByText("Thin 0")).toBeNull();
    });

    it("opens and closes on a click, and remembers what the person chose", () => {
      state.overview = overview({ thin_accounts: thin(9) as never });
      const first = render(
        <MemoryRouter>
          <TooltipProvider>
            <BacklogTab section="sales" />
          </TooltipProvider>
        </MemoryRouter>,
      );
      fireEvent.click(screen.getByRole("button", { name: /Thin accounts/ }));
      expect(screen.getByText("Thin 0")).toBeTruthy();
      first.unmount();
      show();
      expect(screen.getByRole("button", { name: /Thin accounts/ })).toHaveAttribute("aria-expanded", "true");
      fireEvent.click(screen.getByRole("button", { name: /Thin accounts/ }));
      expect(screen.queryByText("Thin 0")).toBeNull();
    });

    it("the whole tab scrolls, and the table keeps room of its own below the cards", () => {
      state.overview = overview({ action_items: hot(2) as never });
      state.page = { items: [account()], total: 1, limit: 50, offset: 0 };
      show();
      const scroller = document.querySelector('[data-tour="backlog-scroll"]') as HTMLElement;
      expect(scroller.className).toContain("overflow-y-auto");
      expect(scroller.contains(screen.getByText("Acme"))).toBe(true);
      expect((screen.getByText("Acme").closest("table")!.parentElement as HTMLElement).className).toContain("min-h-");
    });
  });
});
