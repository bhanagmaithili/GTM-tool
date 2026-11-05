import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { EnrollDialog } from "./EnrollDialog";

const check = vi.fn();
let leftOut: { prospect_id: string; name: string; reason: string }[] = [];
const enroll = vi.fn();
let variables: { sequenceId: string; data: { send_as: string; prospect_ids: string[] } } | undefined;
let checks: { prospect_id: string; name: string; ok: boolean; reason: string | null; blockers?: string[]; also?: string[]; can_override?: boolean }[] = [];
const OPEN_DEAL = { prospect_id: "p1", name: "Jordan Vale", ok: false, reason: "On an open deal (Acme - Beacon)." };
const FINE = { prospect_id: "p2", name: "Riley Lund", ok: true, reason: null };

vi.mock("@/shared/api/generated/sequences/sequences", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api/generated/sequences/sequences")>()),
  enrollLeftOut: async () => leftOut,
  useListSequences: () => ({ data: [{ id: "s1", name: "Beacon 19-day", status: "active", version: 3, step_count: 12 }] }),
  useCheckEnrollment: () => ({
    mutate: (call: typeof variables) => {
      variables = call;
      check(call);
    },
    data: variables ? checks : undefined,
    variables,
    isPending: false,
    error: null,
  }),
  useEnrollPeople: () => ({ mutateAsync: enroll.mockResolvedValue({ enrolled: 1, queued: 0, skipped: [checks[0]] }), isPending: false }),
}));
vi.mock("@/shared/api/generated/prospects/prospects", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api/generated/prospects/prospects")>()),
  listProspects: async () => ({ items: [{ id: "p1" }, { id: "p2" }], total: 2 }),
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { is_admin: false } }) }));

const wrap = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient()}>
    <MemoryRouter>
      <TooltipProvider>{children}</TooltipProvider>
    </MemoryRouter>
  </QueryClientProvider>
);

async function openOn(rows: typeof checks) {
  checks = rows;
  const { rerender } = render(<EnrollDialog prospectIds={rows.map((row) => row.prospect_id)} onClose={vi.fn()} />, { wrapper: wrap });
  fireEvent.change(await screen.findByRole("combobox"), { target: { value: "s1" } });
  await waitFor(() => expect(check).toHaveBeenCalled());
  rerender(<EnrollDialog prospectIds={rows.map((row) => row.prospect_id)} onClose={vi.fn()} />);
}

const held = (id: string, name: string, canOverride: boolean, blockers: string[] = ["teammate"], reason = "Sam Rivera contacted them on 12 Oct.", also: string[] = []) => ({ prospect_id: id, name, ok: false, reason, blockers, also, can_override: canOverride });

describe("EnrollDialog", () => {
  beforeEach(() => {
    check.mockClear();
    enroll.mockClear();
    variables = undefined;
    checks = [OPEN_DEAL, FINE];
    leftOut = [];
  });

  it("lists a finance title as left out before a sequence is picked", async () => {
    leftOut = [{ prospect_id: "p1", name: "Chris Murray", reason: "Finance titles aren't targeted." }];
    render(<EnrollDialog prospectIds={["p1", "p2"]} onClose={vi.fn()} />, { wrapper: wrap });

    expect(await screen.findByText("Left out, whichever sequence you pick:")).toBeInTheDocument();
    expect(screen.getByText("Chris Murray: Finance titles aren't targeted.")).toBeInTheDocument();
    expect(check).not.toHaveBeenCalled();
  });

  it("adds everyone at an account: it says who can't join, and sends them as everyone", async () => {
    const onDone = vi.fn();
    const { rerender } = render(<EnrollDialog account={{ id: "a1", name: "Acme" }} onClose={vi.fn()} onDone={onDone} />, { wrapper: wrap });

    fireEvent.change(await screen.findByRole("combobox"), { target: { value: "s1" } });
    await waitFor(() => expect(check).toHaveBeenCalledWith({ sequenceId: "s1", data: { prospect_ids: ["p1", "p2"], send_as: "me", everyone: true } }));
    rerender(<EnrollDialog account={{ id: "a1", name: "Acme" }} onClose={vi.fn()} onDone={onDone} />);

    expect(screen.getByText("1 person can join.")).toBeInTheDocument();
    expect(screen.getByText("· On an open deal (Acme - Beacon).")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add 1 person" }));

    await waitFor(() => expect(enroll).toHaveBeenCalled());
    expect(enroll.mock.calls[0][0]).toMatchObject({ sequenceId: "s1", data: { prospect_ids: ["p1", "p2"], everyone: true, as_account: true } });
    await waitFor(() => expect(onDone).toHaveBeenCalled());
  });

  it("doesn't ask for that when a rep picked the people by hand", async () => {
    render(<EnrollDialog prospectIds={["p1"]} onClose={vi.fn()} />, { wrapper: wrap });

    fireEvent.change(await screen.findByRole("combobox"), { target: { value: "s1" } });
    await waitFor(() => expect(check).toHaveBeenCalledWith({ sequenceId: "s1", data: { prospect_ids: ["p1"], send_as: "me", everyone: false } }));
  });

  it("overrides nobody by default, and asks an AE why before adding them", async () => {
    await openOn([held("p1", "Jordan Vale", true), FINE]);

    expect(screen.getByRole("button", { name: "Add 1 person" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "Override" }));
    const confirm = screen.getByRole("button", { name: "Override 1 person" });
    expect(confirm).toBeDisabled();

    fireEvent.change(screen.getByLabelText(/Why should they join anyway/), { target: { value: "ok" } });
    expect(confirm).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Why should they join anyway/), { target: { value: "Sam handed this over" } });
    fireEvent.click(confirm);

    expect(screen.getByText("Overriding")).toBeInTheDocument();
    expect(screen.getByText(/1 person more by override/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add 2 people" }));

    await waitFor(() => expect(enroll).toHaveBeenCalled());
    expect(enroll.mock.calls[0][0].data.overrides).toEqual([{ prospect_id: "p1", reason: "Sam handed this over" }]);
  });

  it("overrides a whole group or one person in it, and can take it back", async () => {
    await openOn([held("p1", "Jordan Vale", true), held("p3", "Casey Moss", true), FINE]);

    fireEvent.click(screen.getByRole("button", { name: "Override all 2" }));
    fireEvent.change(screen.getByLabelText(/Why should these 2 join anyway/), { target: { value: "Sam handed these over" } });
    fireEvent.click(screen.getByRole("button", { name: "Override 2 people" }));
    expect(screen.getByRole("button", { name: "Add 3 people" })).toBeEnabled();

    fireEvent.click(screen.getByRole("button", { name: "Undo all 2" }));
    expect(screen.getByRole("button", { name: "Add 1 person" })).toBeEnabled();

    fireEvent.click(screen.getByRole("button", { name: "Override all 2" }));
    fireEvent.change(screen.getByLabelText(/Why should these 2 join anyway/), { target: { value: "Sam handed these over" } });
    fireEvent.click(screen.getByRole("button", { name: "Override 2 people" }));
    fireEvent.click(screen.getByRole("button", { name: "Undo override for Casey Moss" }));
    expect(screen.getByRole("button", { name: "Add 2 people" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "Add 2 people" }));

    await waitFor(() => expect(enroll).toHaveBeenCalled());
    expect(enroll.mock.calls[0][0].data.overrides).toEqual([{ prospect_id: "p1", reason: "Sam handed these over" }]);
  });

  it("lets someone with only overrides add them, when nobody else can join", async () => {
    await openOn([held("p1", "Jordan Vale", true)]);

    expect(screen.getByText("No one here can join right now.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add 0 people" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Override" }));
    fireEvent.change(screen.getByLabelText(/Why should they join anyway/), { target: { value: "Sam handed this over" } });
    fireEvent.click(screen.getByRole("button", { name: "Override 1 person" }));

    expect(screen.getByRole("button", { name: "Add 1 person" })).toBeEnabled();
  });

  it("groups a cool-down, and says what else an override lets them past", async () => {
    await openOn([held("p1", "Jordan Vale", true, ["cooldown", "teammate"], "In cool-down until 14 Nov: they were emailed recently.", ["Sam Rivera contacted them on 12 Oct."])]);

    const group = screen.getByRole("region", { name: "In cool-down" });
    expect(group).toHaveTextContent("Jordan Vale · In cool-down until 14 Nov: they were emailed recently.");
    expect(group).toHaveTextContent("Also: Sam Rivera contacted them on 12 Oct.");
    expect(screen.getByRole("button", { name: "Override" })).toBeInTheDocument();
  });

  it("offers an SDR no override, and says who can", async () => {
    await openOn([held("p1", "Jordan Vale", false), FINE]);

    expect(screen.getByText("· Sam Rivera contacted them on 12 Oct.")).toBeInTheDocument();
    expect(screen.getByText("Only their AE, their SDR or an admin can override this.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Override/ })).not.toBeInTheDocument();
  });

  it("never offers an override on what can't be overridden", async () => {
    await openOn([held("p1", "Jordan Vale", false, [], "Marked do not contact."), FINE]);

    expect(screen.getByRole("region", { name: "Can't be added" })).toHaveTextContent("Jordan Vale · Marked do not contact.");
    expect(screen.queryByRole("button", { name: /^Override/ })).not.toBeInTheDocument();
    expect(screen.queryByText("Only their AE, their SDR or an admin can override this.")).not.toBeInTheDocument();
  });

  it("shows a do not contact with what was recorded, and asks for a reason that names the opt-out", async () => {
    await openOn([held("p1", "Pat Lee", true, ["do_not_contact"], "Marked do not contact on 12 Oct: Opted out by replying: please stop."), FINE]);

    expect(screen.getByRole("region", { name: "Marked do not contact" })).toHaveTextContent("Pat Lee · Marked do not contact on 12 Oct: Opted out by replying: please stop.");
    fireEvent.click(screen.getByRole("button", { name: "Override" }));
    expect(screen.getByText(/and what they opted out of/)).toBeInTheDocument();
  });

  it("says only the account's AE or SDR can go past a no", async () => {
    await openOn([held("p1", "Pat Lee", false, ["do_not_contact"], "Marked do not contact."), FINE]);

    expect(screen.getByText("Only the account's AE or SDR, or an admin, can add them past this.")).toBeInTheDocument();
  });
});
