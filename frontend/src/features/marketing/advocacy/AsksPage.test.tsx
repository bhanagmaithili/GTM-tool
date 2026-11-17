import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { AsksPage } from "./AsksPage";

const api = vi.hoisted(() => ({ list: vi.fn(), report: vi.fn(), outcome: vi.fn(), create: vi.fn(), eligibility: vi.fn(), me: vi.fn(), flip: vi.fn() }));
vi.mock("@/shared/api/generated/advocacy/advocacy", () => ({
  useListAdvocacyAsks: () => ({ data: api.list(), isLoading: false, error: null }),
  useGetAskReport: () => ({ data: api.report() }),
  useRecordAskOutcome: () => ({ mutateAsync: api.outcome, isPending: false }),
  useCreateAdvocacyAsk: () => ({ mutateAsync: api.create, isPending: false }),
  useGetAskEligibility: () => ({ data: api.eligibility() }),
  useListCustomerAccounts: () => ({ data: [{ id: "a1", name: "Encore Co" }] }),
  useGetAdvocacySettings: () => ({ data: { case_study_needs_signoff: true, ask_cooldown_days: 90 } }),
  useChangeAdvocacySettings: () => ({ mutateAsync: api.flip, isPending: false }),
  getListAdvocacyAsksQueryKey: () => ["asks"],
  getGetAskReportQueryKey: () => ["ask-report"],
  getGetAdvocacySettingsQueryKey: () => ["advocacy-settings"],
}));
vi.mock("./ReviewAsksPanel", () => ({ ReviewAsksPanel: () => null }));
vi.mock("./ReviewAskSettings", () => ({ ReviewAskSettings: () => null }));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: api.me() }) }));

const ask = (over = {}) => ({
  id: "k1", account: { id: "a1", name: "Encore Co" }, kind: "review", status: "asked", asked_by: { id: "u1", name: "Harika" }, asked_on: "2026-11-10", contact_name: "Jo Park", note: "G2 review after go-live",
  outcome_note: null, outcome_on: null, next_ask_allowed_on: "2027-02-08", can_record: true, ...over,
});

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <AsksPage />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Advocacy asks", () => {
  beforeEach(() => {
    api.list.mockReset().mockReturnValue([ask(), ask({ id: "k2", status: "agreed", can_record: false, account: { id: "a2", name: "Other Co" } })]);
    api.report.mockReset().mockReturnValue({ weeks: [{ week_start: "2026-11-09", asked: 2, agreed: 1, declined: 0, no_response: 0, done: 0, still_open: 1 }] });
    api.outcome.mockReset().mockResolvedValue({});
    api.create.mockReset().mockResolvedValue({});
    api.eligibility.mockReset().mockReturnValue(undefined);
    api.me.mockReset().mockReturnValue({ is_admin: false, view_only: false });
    api.flip.mockReset().mockResolvedValue({});
  });

  it("lists the asks with when the next one is allowed, and the weekly table", () => {
    show();
    expect(screen.getByText("Encore Co")).toBeInTheDocument();
    expect(screen.getAllByText(/Asked .* by Harika · Jo Park · next ask allowed/).length).toBe(2);
    expect(screen.getByText("Asks per week and how they ended")).toBeInTheDocument();
    expect(screen.getByText("A customer isn't asked again within 90 days of the last ask.")).toBeInTheDocument();
  });

  it("offers the outcome buttons only to someone who may record one, and sends the chosen status", async () => {
    show();
    expect(screen.getAllByRole("button", { name: "They agreed" })).toHaveLength(1); // the agreed ask has no buttons for this person
    await userEvent.click(screen.getByRole("button", { name: "They declined" }));
    expect(api.outcome).toHaveBeenCalledWith({ askId: "k1", data: { status: "declined" } });
  });

  it("shows the cool-down refusal in the dialog and won't log the ask", async () => {
    api.eligibility.mockReturnValue({ ok: false, reason: "This customer was asked on 10 Nov 2026. The next ask is allowed from 08 Feb 2027 (90-day rule)." });
    show();
    await userEvent.click(screen.getByRole("button", { name: /Log an ask/ }));
    await userEvent.selectOptions(screen.getByLabelText("Customer"), "a1");
    expect(screen.getByText(/The next ask is allowed from 08 Feb 2027/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Log the ask" })).toBeDisabled();
    expect(api.create).not.toHaveBeenCalled();
  });

  it("lets an admin change the days between asks", async () => {
    api.me.mockReturnValue({ is_admin: true, view_only: false });
    show();
    const box = screen.getByLabelText("Days between asks");
    await userEvent.clear(box);
    await userEvent.type(box, "30");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(api.flip).toHaveBeenCalledWith({ data: { ask_cooldown_days: 30 } });
  });
});
