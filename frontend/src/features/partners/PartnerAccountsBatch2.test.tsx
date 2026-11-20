import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { PartnerBulkBar } from "./PartnerBulkBar";
import { PartnerPeople } from "./PartnerPeople";
import { PartnerStatus } from "./PartnerStatus";

const api = vi.hoisted(() => ({ change: vi.fn(), bulk: vi.fn(), ok: vi.fn(), warn: vi.fn(), fail: vi.fn() }));
const account = { id: "c1", name: "Devsinc", domain: "devsinc.example", ae: null, sdr: null, partner_types: [], tier: null, motion: null, platforms: [], source: null, status: null, partner_deals: 0, last_touch_at: null, status_reason: null, practice: null, also_sales: null, deals: [], sourced_sales_deals: [] };

// The People card also reads which campaign each person is in (20 Nov 2026); nobody here is in one.
vi.mock("@/shared/api/generated/timeline/timeline", () => ({ useGetCampaignTimeline: () => ({ data: { rows: [] } }) }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn(), invalidateQueries: vi.fn(async () => undefined) }) }));
vi.mock("@/shared/api/generated/partner-accounts/partner-accounts", () => ({
  useChangePartnerAccount: () => ({ mutate: api.change, isPending: false }),
  useBulkChangePartnerAccounts: () => ({ mutate: api.bulk, isPending: false }),
  getGetPartnerAccountQueryKey: (id: string) => ["partner", id],
  getListPartnerAccountsQueryKey: () => ["list"],
  usePartnerAccountPeople: () => ({ data: [{ id: "p1", name: "Priya Lee", title: "Head of SAP", status: "ready", linkedin_status: null, last_contact_at: null }], isLoading: false }),
  usePartnerAccountActivity: () => ({ data: [{ at: "2026-11-05T10:00:00", kind: "email", person: "Priya Lee", summary: "Intro email" }], isLoading: false }),
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { id: "u1", role: "ae", is_admin: false, view_only: false } }) }));
vi.mock("@/features/reach/reach", () => ({ useReach: () => ({ email: vi.fn(), call: vi.fn() }) }));
vi.mock("@/shared/ui", async (load) => ({ ...(await load<object>()), toast: Object.assign(vi.fn(), { success: api.ok, warning: api.warn, error: api.fail }) }));

describe("Partner account status, people and bulk change", () => {
  beforeEach(() => Object.values(api).forEach((fn) => fn.mockClear()));

  it("Not a fit asks for a reason before it saves anything", async () => {
    render(<TooltipProvider><PartnerStatus account={account as never} /></TooltipProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Not a fit" }));
    const mark = screen.getByRole("button", { name: "Mark Not a fit" });
    expect(mark.hasAttribute("disabled")).toBe(true);
    fireEvent.change(screen.getByLabelText("Why"), { target: { value: "no" } });
    expect(mark.hasAttribute("disabled")).toBe(true);
    fireEvent.change(screen.getByLabelText("Why"), { target: { value: "Delivers no implementation work" } });
    fireEvent.click(mark);
    await waitFor(() => expect(api.change).toHaveBeenCalledWith({ companyId: "c1", data: { status: "not_a_fit", status_reason: "Delivers no implementation work" } }, expect.anything()));
  });

  it("a stopped account shows its reason and goes back to Active in one click", () => {
    render(<TooltipProvider><PartnerStatus account={{ ...account, status: "dnd", status_reason: "Asked us to stop" } as never} /></TooltipProvider>);
    expect(screen.getByText("Asked us to stop")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Back to Active" }));
    expect(api.change).toHaveBeenCalledWith({ companyId: "c1", data: { status: "active" } }, expect.anything());
  });

  it("lists the people and the recent activity", () => {
    render(<MemoryRouter><PartnerPeople companyId="c1" /></MemoryRouter>);
    expect(screen.getByRole("link", { name: /Priya Lee/ }).getAttribute("href")).toBe("/partners/prospects/p1");
    expect(screen.getByText("Intro email")).toBeTruthy();
  });

  it("the bulk bar shows nothing with nothing ticked, and asks for a reason before it stops several accounts", () => {
    const { container } = render(<PartnerBulkBar ids={[]} team={[]} onClear={vi.fn()} />);
    expect(container.firstChild).toBeNull();
    render(<PartnerBulkBar ids={["a", "b"]} team={[{ id: "u1", name: "Anandraj", role: "ae" }]} onClear={vi.fn()} />);
    expect(screen.getByText("2 selected")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Set partner AE"), { target: { value: "u1" } });
    expect(api.bulk).toHaveBeenCalledWith({ data: { company_ids: ["a", "b"], ae_id: "u1" } }, expect.anything());
    fireEvent.click(screen.getByRole("button", { name: "Do not contact" }));
    expect(screen.getByRole("button", { name: "Mark Do not contact" }).hasAttribute("disabled")).toBe(true);
  });
});
