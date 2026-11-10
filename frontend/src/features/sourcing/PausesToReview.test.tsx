import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PausesToReview } from "./PausesToReview";

const api = vi.hoisted(() => ({ approve: vi.fn(), sendBack: vi.fn(), rows: [] as unknown[] }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  approvePause: api.approve,
  sendPauseBack: api.sendBack,
  getListPausesToReviewQueryKey: () => ["pauses"],
  useListPausesToReview: () => ({ data: api.rows, isLoading: false }),
}));

const row = {
  batch_id: "b1", scope: "account", rep_id: "u1", rep_name: "Pravalika", reason: "account_on_hold", reason_label: "Account on hold", comment: "Their budget freeze runs to January.", resume_on: "2027-01-05",
  created_at: "2026-11-04T10:00:00Z", accounts: ["Acme"], people: [{ pause_id: "p1", contact_id: "c1", name: "Dana Lee", campaign: "Beacon 19-day" }, { pause_id: "p2", contact_id: "c2", name: "Mo Lee", campaign: "Beacon 19-day" }],
}; // prettier-ignore

function show() {
  render(
    <MemoryRouter>
      <PausesToReview />
    </MemoryRouter>,
  );
}

describe("Pauses to review", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.rows = [row];
    api.approve.mockResolvedValue(undefined);
    api.sendBack.mockResolvedValue(undefined);
  });

  it("shows who paused what, why, and everyone it paused at once", () => {
    show();
    const item = within(screen.getByRole("list", { name: "Pauses to review" })).getAllByRole("listitem")[0];
    expect(item).toHaveTextContent("Pravalika");
    expect(item).toHaveTextContent("Whole account");
    expect(item).toHaveTextContent("Account on hold: Their budget freeze runs to January.");
    expect(item).toHaveTextContent("Acme");
    expect(within(item).getByRole("link", { name: "Dana Lee" })).toHaveAttribute("href", "/prospects/c1");
    expect(within(item).getByRole("link", { name: "Mo Lee" })).toBeInTheDocument();
  });

  it("Approve for a whole account asks, with Not a fit ticked, and sends the choice", async () => {
    show();
    api.approve.mockResolvedValue({ marked: 1, left: [] });
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    const box = within(screen.getByRole("dialog")).getByRole("checkbox");
    expect(box).toBeChecked();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("b1", { mark_not_a_fit: true }));
  });

  it("unticked, it approves without marking the account", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("checkbox"));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("b1", { mark_not_a_fit: false }));
  });

  it("Approve for one person's pause is a single click and marks nothing", async () => {
    api.rows = [{ ...row, scope: "person" }];
    show();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("b1", {}));
  });

  it("Send back takes an optional note for the rep", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Send back" }));
    fireEvent.change(screen.getByLabelText("A note for them (optional)"), { target: { value: "Call them first" } });
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Send back" }));
    await waitFor(() => expect(api.sendBack).toHaveBeenCalledWith("b1", { note: "Call them first" }));
  });

  it("says so when nothing's waiting", () => {
    api.rows = [];
    show();
    expect(screen.getByText("No pauses waiting for review.")).toBeInTheDocument();
  });
});
