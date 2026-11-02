import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { EnrollDialog } from "./EnrollDialog";

const check = vi.fn();
const enroll = vi.fn();
let variables: { sequenceId: string; data: { send_as: string; prospect_ids: string[] } } | undefined;
const checks = [
  { prospect_id: "p1", name: "Jordan Vale", ok: false, reason: "On an open deal (Acme - Beacon)." },
  { prospect_id: "p2", name: "Riley Lund", ok: true, reason: null },
];

vi.mock("@/shared/api/generated/sequences/sequences", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api/generated/sequences/sequences")>()),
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

describe("EnrollDialog", () => {
  beforeEach(() => {
    check.mockClear();
    enroll.mockClear();
    variables = undefined;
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
});
