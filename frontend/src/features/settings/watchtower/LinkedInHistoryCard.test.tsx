import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { LinkedInHistoryCard } from "./LinkedInHistoryCard";

const rep = (id: string, name: string, last: object | null = null) => ({ user: { id, name }, last, test_items: 0 });
const view = {
  enabled: true, can_manage: true,
  reps: [rep("u1", "Sam Sdr", { id: "r1", test: false, status: "done", requested_at: "2026-11-04T10:00:00Z", requested_by: null, batches_in: 10, batches_total: 10, conversations: 100, matched: 20, unmatched: 80, imported: 41, duplicates: 0, flagged: 1, stop_reason: null, stop_detail: null, last_at: null, done_at: "2026-11-04T12:00:00Z" }), rep("u2", "Ari Ae")],
  opt_outs: [{ prospect: { id: "p1", name: "Dana Lee" }, account: "Kyriba", text: "Not interested, thanks", flagged_at: "2026-11-04T12:00:00Z" }],
};  // prettier-ignore
const api = vi.hoisted(() => ({ request: vi.fn(), confirm: vi.fn(), toggle: vi.fn() }));
vi.mock("@/shared/api/generated/linkedin-history/linkedin-history", () => ({
  useLinkedinHistory: () => ({ data: view, isLoading: false, isError: false }),
  getLinkedinHistoryQueryKey: () => ["history"],
  requestLinkedinHistory: api.request,
  confirmLinkedinOptOut: api.confirm,
  dismissLinkedinOptOut: vi.fn(),
  clearLinkedinHistoryTests: vi.fn(),
  switchLinkedinHistory: api.toggle,
}));

function show(mineOnly?: string) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <LinkedInHistoryCard mineOnly={mineOnly} />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("LinkedIn history in Settings (spec 48.3)", () => {
  it("shows each rep's import, asks for one, and reviews a possible opt-out", async () => {
    api.request.mockResolvedValue(view);
    api.confirm.mockResolvedValue(undefined);
    show();
    expect(screen.getByText("Done: 41 messages from 20 people; 80 conversations dropped")).toBeTruthy();
    expect(screen.getByText("Not requested")).toBeTruthy();
    await userEvent.click(screen.getAllByRole("button", { name: "Import history" })[1]);
    await waitFor(() => expect(api.request).toHaveBeenCalledWith("u2", { test: false }));
    await userEvent.click(screen.getByRole("button", { name: "Confirm: do not contact" }));
    await waitFor(() => expect(api.confirm).toHaveBeenCalledWith("p1"));
  });

  it("shows a rep only their own row and no switch", () => {
    show("u2");
    expect(screen.queryByText("Sam Sdr")).toBeNull();
    expect(screen.getByText("Ari Ae")).toBeTruthy();
    expect(screen.queryByRole("switch", { name: "Import LinkedIn history" })).toBeNull();
  });
});
