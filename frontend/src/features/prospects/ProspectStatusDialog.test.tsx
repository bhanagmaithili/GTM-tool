import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { PicklistOption } from "@/shared/api/generated/model";
import { setAccountStatus, setProspectStatus } from "@/shared/api/legacy";
import { ProspectStatusDialog } from "./ProspectStatusDialog";

vi.mock("@/shared/api/legacy", () => ({
  setProspectStatus: vi.fn().mockResolvedValue({}),
  setAccountStatus: vi.fn().mockResolvedValue({}),
}));

const STATUSES: PicklistOption[] = [
  { value: "cold", label: "Cold" },
  { value: "meeting_booked", label: "Meeting Booked", color: "purple", flags: { updates_account: true } },
  { value: "dnd", label: "DND", color: "red", flags: { requires_reason: true } },
];

const prospect = { id: "p1", name: "Ana Diaz", status: "cold", account: { id: "a1", name: "Acme", domain: "acme.example", status: null } };

function open() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ProspectStatusDialog prospect={prospect} options={STATUSES} open onOpenChange={() => undefined} />
    </QueryClientProvider>,
  );
}

describe("ProspectStatusDialog", () => {
  beforeEach(() => vi.clearAllMocks());

  it("asks for a reason when the workspace flags the status", async () => {
    open();
    await userEvent.click(screen.getByRole("radio", { name: /DND/ }));
    const save = screen.getByRole("button", { name: "Save status" });
    expect(save).toBeDisabled();

    await userEvent.type(screen.getByRole("textbox"), "Asked us to stop calling");
    await userEvent.click(save);

    expect(setProspectStatus).toHaveBeenCalledWith("p1", "dnd", "Asked us to stop calling");
    expect(setAccountStatus).not.toHaveBeenCalled();
  });

  it("moves the account too for statuses flagged updates_account", async () => {
    open();
    await userEvent.click(screen.getByRole("radio", { name: /Meeting Booked/ }));
    expect(screen.getByText(/Acme moves to Meeting Booked as well/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Save status" }));

    expect(setProspectStatus).toHaveBeenCalledWith("p1", "meeting_booked", null);
    expect(setAccountStatus).toHaveBeenCalledWith("a1", "meeting_booked");
  });
});
