import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { LeadInbox } from "./LeadInboxPage";
import { closedLine, holders, tabOfStatus } from "./inboxTabs";
import { LeadRow } from "./LeadRow";

const api = vi.hoisted(() => ({ inbox: vi.fn(), access: vi.fn(), activate: vi.fn(), overturn: vi.fn(), decide: vi.fn() }));
vi.mock("@/shared/session/auth", async (original) => ({ ...(await original<typeof import("@/shared/session/auth")>()), useAuth: () => ({ isImpersonating: false, impersonatedUser: null }) }));
vi.mock("@/shared/api/generated/intake/intake", () => ({ decideInboundLead: api.decide, overturnNotAFit: api.overturn, useGetLeadInbox: (params: unknown) => api.inbox(params) }));
vi.mock("./inboxTabs", async (original) => ({ ...(await original<typeof import("./inboxTabs")>()), activateLeadAccount: api.activate }));
vi.mock("./useInbox", () => ({ useInboxAccess: () => api.access(), useRefreshInbox: () => vi.fn() }));

const base = { id: "l1", received_at: "2026-11-18T05:00:00Z", source: "api", status: "marketing_lead", channel_label: "Website", first_name: "Cy", last_name: "Foe", email: "cy@x.example", account: null, prospect: null, side: "sales" };
const sdr = { id: "u1", name: "Mahesh" };
const view = (path: string, workspace: "sales" | "partner" = "sales") =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider><MemoryRouter initialEntries={[path]}><LeadInbox workspace={workspace} /></MemoryRouter></TooltipProvider>
    </QueryClientProvider>,
  );
const rows = (fields: Record<string, unknown>, on = vi.fn(), canTriage = true) =>
  render(<MemoryRouter><LeadRow lead={{ ...base, ...fields } as never} now={new Date("2026-11-18T06:00:00Z")} canTriage={canTriage} on={on} /></MemoryRouter>);

describe("the four tabs", () => {
  beforeEach(() => {
    api.access.mockReturnValue({ admin: false, addsMarketingLeads: false, triage: true });
    api.inbox.mockReturnValue({ isPending: false, isError: false, data: { items: [], counts: {}, tab_counts: { new: 3, assigned: 5, closed: 2, duplicates: 1 }, tag_counts: { pending: 2, active: 3 }, can_approve: true } });
  });

  it("shows New, Assigned, Not a fit and Duplicates with their counts, and no Tests tab", () => {
    view("/marketing-inbound");
    expect(screen.getAllByRole("tab").map((tab) => tab.textContent)).toEqual(["New 3", "Assigned 5", "Not a fit 2", "Duplicates 1"]);
  });

  it("asks the server for the tab, hiding tests, and keeps New's Sales, Partners and Unclear queues", () => {
    view("/marketing-inbound");
    expect(api.inbox).toHaveBeenCalledWith(expect.objectContaining({ tab: "new", tests: "hide", side: "sales" }));
    expect(screen.getByText("Sales leads")).toBeTruthy();
    expect(screen.getByText(/^Unclear/)).toBeTruthy();
  });

  it("has no sub tabs under Assigned, but the Pending / Active filter with its counts, and sends the tag", () => {
    view("/marketing-inbound?tab=assigned&tag=pending&side=unclear");
    expect(api.inbox).toHaveBeenCalledWith(expect.objectContaining({ tab: "assigned", tag: "pending", side: "sales" }));
    expect(screen.queryByText("Sales leads")).toBeNull(); // the Sales / Unclear queues belong to New only
    expect(screen.getByText("Pending account activation 2")).toBeTruthy();
    expect(screen.getByText("Active 3")).toBeTruthy();
    fireEvent.click(screen.getByText("Active 3"));
  });

  it("Tests is a filter, and an old ?status=duplicate link still opens Duplicates", () => {
    view("/marketing-inbound?status=duplicate&tests=only");
    expect(api.inbox).toHaveBeenCalledWith(expect.objectContaining({ tab: "duplicates", tests: "only" }));
    expect(tabOfStatus("rejected")).toBe("closed");
    expect(tabOfStatus("converted")).toBe("assigned");
  });

  it("gives Partnerships the same tabs, asking for its own side", () => {
    view("/partners/marketing-inbound?tab=closed", "partner");
    expect(screen.getAllByRole("tab").map((tab) => tab.textContent?.replace(/\s*\d+$/, ""))).toEqual(["New", "Assigned", "Not a fit", "Duplicates"]);
    expect(api.inbox).toHaveBeenCalledWith(expect.objectContaining({ tab: "closed", side: "partnership" }));
  });
});

describe("an Assigned row", () => {
  it("names its SDR and AE to anyone, with the one tag it has", () => {
    rows({ assigned_to: sdr, ae: { id: "u2", name: "Olive Owner" }, tag: "active", tag_why: "Olive owns the account." }, vi.fn(), false);
    expect(screen.getByLabelText("Assigned to").textContent).toBe("SDR Mahesh · AE Olive Owner");
    expect(screen.getByText("Active account / deal")).toBeTruthy();
    expect(screen.queryByText("Pending account activation")).toBeNull();
    expect(screen.queryByRole("button", { name: "Approve account" })).toBeNull();
  });

  it("offers Approve account only when the server says you may, on a pending row", () => {
    const on = vi.fn();
    rows({ assigned_to: sdr, tag: "pending", can_activate: true }, on, false);
    expect(screen.getByText("Pending account activation")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Approve account" }));
    expect(on).toHaveBeenCalledWith("activate");
  });

  it("shows a pending row without approval to a viewer who cannot approve", () => {
    rows({ assigned_to: sdr, tag: "pending", can_activate: false });
    expect(screen.getByText("Pending account activation")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve account" })).toBeNull();
  });
});

describe("a Not a fit row", () => {
  it("says who closed it and why, and has one Reopen action for Not a fit and Rejected alike", () => {
    expect(closedLine({ closed_by: "agent", reason: "Not a target account", decided_by: null })).toBe("Not a fit, by the qualifying agent: Not a target account");
    expect(closedLine({ closed_by: "person", reason: "Competitor", decided_by: { id: "u", name: "Annie" } })).toBe("Not a fit, by Annie: Competitor");
    for (const status of ["not_a_fit", "rejected"]) {
      const on = vi.fn();
      const { unmount } = rows({ status, closed_by: status === "rejected" ? "person" : "agent", reason: "Spam", decided_by: status === "rejected" ? { id: "u", name: "Annie" } : null }, on);
      fireEvent.click(screen.getByRole("button", { name: "Reopen" }));
      expect(on).toHaveBeenCalledWith("reopen");
      expect(screen.queryByRole("button", { name: "Overturn" })).toBeNull();
      expect(screen.queryByRole("button", { name: "Back to the inbox" })).toBeNull();
      unmount();
    }
  });

  it("calls the Partnerships and Sales close button the same: Not a fit", () => {
    rows({ status: "pending", side: "partnership" });
    expect(screen.getByRole("button", { name: "Not a fit" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Reject" })).toBeNull();
  });

  it("holders names nobody when nobody has it", () => {
    expect(holders({})).toBeNull();
  });
});
