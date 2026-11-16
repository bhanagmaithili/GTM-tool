import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/shared/api/http";

import { SequenceStartDialog } from "./SequenceStartDialog";

const api = vi.hoisted(() => ({ preview: vi.fn(), previewMine: vi.fn(), start: vi.fn(), startMine: vi.fn() }));
vi.mock("@/shared/api/generated/event-accounts/event-accounts", () => ({
  getListEventAccountsQueryKey: (id: string) => ["accounts", id],
  previewEventSequence: api.preview,
  previewMyEventSequence: api.previewMine,
  startEventSequence: api.start,
  startMyEventSequence: api.startMine,
}));
vi.mock("@/shared/api/generated/sequences/sequences", () => ({ useListSequences: () => ({ data: [{ id: "s1", name: "Outbound", reviewed: true, closed_to_new: false }] }) }));

const person = (fields: object) => ({ prospect_id: "p", name: "Gia", title: "VP", account_id: "a", account_name: "Good Co", status: "will_start", reason: null, flags: [], ...fields });
const preview = {
  group: "already_prospected",
  sequence_id: "s1",
  counts: { people: 4, will_start: 2, left_out: 2, accounts: 3 },
  people: [
    person({ prospect_id: "p1", name: "Gia" }),
    person({ prospect_id: "p2", name: "Cee", title: "CEO", account_name: "Cust Co", flags: ["customer", "ceo"] }),
    person({ prospect_id: "p3", name: "Dan", account_name: "Dnd Co", status: "left_out", reason: "Their account is marked do not contact." }),
    person({ prospect_id: "p4", name: "Pam at Partner Co", account_name: "Partner Co", status: "left_out", reason: "Partnerships-only account: not started from here." }),
  ],
};

const show = (props: Partial<{ accountId: string }> = {}) => {
  const onClose = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SequenceStartDialog eventId="e1" group="already_prospected" open onClose={onClose} {...props} />
    </QueryClientProvider>,
  );
  return onClose;
};

describe("starting a sequence from the event page", () => {
  beforeEach(() => {
    Object.values(api).forEach((fn) => fn.mockReset());
    api.preview.mockResolvedValue(preview);
    api.previewMine.mockResolvedValue(preview);
    api.start.mockResolvedValue({ enrolled: 2, queued: 0, left_out: [{}, {}] });
    api.startMine.mockResolvedValue({ enrolled: 2, queued: 0, left_out: [{}, {}] });
  });

  it("shows who would start and who is left out and why, and starts nothing until Confirm", async () => {
    show();
    expect(screen.getByRole("button", { name: "Confirm" })).toBeDisabled();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "s1" } });
    expect(await screen.findByText("4 people at 3 accounts: 2 will start, 2 left out.")).toBeInTheDocument();
    expect(api.preview).toHaveBeenCalledWith("e1", { sequence_id: "s1", group: "already_prospected" });
    expect(screen.getByText("Check these: customers, CEOs, below Director (1)")).toBeInTheDocument();
    expect(screen.getByText("Customer")).toBeInTheDocument();
    expect(screen.getAllByText("CEO")).toHaveLength(2); // the title and the badge
    expect(screen.getByText("Their account is marked do not contact.")).toBeInTheDocument();
    expect(screen.getByText("Partnerships-only account: not started from here.")).toBeInTheDocument();
    expect(api.start).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Confirm: start 2" }));
    await waitFor(() => expect(api.start).toHaveBeenCalledWith("e1", { sequence_id: "s1", group: "already_prospected" }));
  });

  it("Cancel closes without starting anything", async () => {
    const onClose = show();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "s1" } });
    await screen.findByText(/will start/);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onClose).toHaveBeenCalled();
    expect(api.start).not.toHaveBeenCalled();
  });

  it("a rep's own account uses the own-accounts preview and start", async () => {
    show({ accountId: "row1" });
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "s1" } });
    await screen.findByText(/will start/);
    expect(api.previewMine).toHaveBeenCalledWith("e1", { sequence_id: "s1", group: "already_prospected", account_ids: ["row1"] });
    fireEvent.click(screen.getByRole("button", { name: "Confirm: start 2" }));
    await waitFor(() => expect(api.startMine).toHaveBeenCalled());
    expect(api.preview).not.toHaveBeenCalled();
    expect(api.start).not.toHaveBeenCalled();
  });

  it("cannot be confirmed when nobody would start", async () => {
    api.preview.mockResolvedValue({ ...preview, counts: { people: 1, will_start: 0, left_out: 1, accounts: 1 }, people: [preview.people[3]] });
    show();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "s1" } });
    await screen.findByText("1 people at 1 accounts: 0 will start, 1 left out.");
    expect(screen.getByRole("button", { name: "Confirm: start 0" })).toBeDisabled();
  });

  it("shows an active-deal account as a personal invite task for the deal owner, and Confirm makes it", async () => {
    api.preview.mockResolvedValue({
      ...preview,
      counts: { people: 0, will_start: 0, left_out: 0, accounts: 1, invites: 1 },
      people: [],
      invites: [{ account_id: "a9", account_name: "Deal Co", owner: { id: "u1", name: "Ada" }, task_made: true }],
    });
    api.start.mockResolvedValue({ enrolled: 0, queued: 0, left_out: [], invites: [{ account_id: "a9", account_name: "Deal Co", owner: { id: "u1", name: "Ada" }, task_made: true }] });
    show();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "s1" } });
    expect(await screen.findByText("Personal invite tasks (1)")).toBeInTheDocument();
    expect(screen.getByText("Deal Co")).toBeInTheDocument();
    expect(screen.getByText("Personal invite task for Ada")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Confirm: start 0 and make 1 invite task" }));
    await waitFor(() => expect(api.start).toHaveBeenCalled());
  });

  it("says an invite task was already made", async () => {
    api.preview.mockResolvedValue({ ...preview, counts: { people: 0, will_start: 0, left_out: 0, accounts: 1, invites: 1 }, people: [], invites: [{ account_id: "a9", account_name: "Deal Co", owner: { id: "u1", name: "Ada" }, task_made: false }] });
    show();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "s1" } });
    expect(await screen.findByText("Personal invite task for Ada (already made)")).toBeInTheDocument();
  });

  it("shows the server's refusal inside the dialog when Start is refused", async () => {
    api.start.mockRejectedValue(new ApiError(422, "Unprocessable", "This sequence sends on its own, so nobody new can join it."));
    show();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "s1" } });
    await screen.findByText(/will start/);
    fireEvent.click(screen.getByRole("button", { name: "Confirm: start 2" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This sequence sends on its own, so nobody new can join it.");
  });

  it("shows the refusal inside the dialog when the check is refused", async () => {
    api.preview.mockRejectedValue(new ApiError(422, "Unprocessable", "Publish the sequence (and set it live) before adding people."));
    show();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "s1" } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Publish the sequence");
  });
});
