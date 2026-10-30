import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { BacklogOverview, BacklogPage } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { BacklogTab } from "./BacklogTab";

const state = vi.hoisted(() => ({ overview: null as BacklogOverview | null, page: null as BacklogPage | null }));

vi.mock("./AccountPanel", () => ({ AccountPanel: () => null }));
vi.mock("./useRefreshSourcing", () => ({ useRefreshSourcing: () => vi.fn(), reportResult: vi.fn(), reportError: vi.fn() }));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [] }) }));
vi.mock("@/shared/api/generated/intent/intent", () => ({ resolveIntentAlert: vi.fn(), snoozeIntentAlert: vi.fn() }));
vi.mock("@/shared/api/legacy", () => ({ updateDeal: vi.fn() }));
vi.mock("@/shared/api/generated/sourcing/sourcing", () => ({
  useGetSourcingBacklogOverview: () => ({ data: state.overview, isLoading: false, error: null }),
  useListSourcingBacklog: () => ({ data: state.page, isLoading: false, error: null, refetch: vi.fn() }),
  assignSourcedAccounts: vi.fn(),
  snoozeSourcedAccounts: vi.fn(),
  dismissSourcedAccounts: vi.fn(),
}));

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
});
