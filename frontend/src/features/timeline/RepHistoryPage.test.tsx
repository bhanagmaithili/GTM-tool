import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { RepHistoryPage } from "./RepHistoryPage";
import { rangeDays } from "./repHistoryRange";

const me = { data: { id: "me-1", is_admin: false } };
const getRepTimeline = vi.fn();

vi.mock("@/shared/session/me", () => ({ useMe: () => me }));
vi.mock("@/shared/api/generated/timeline/timeline", () => ({
  getGetRepTimelineQueryKey: (id: string) => ["/api/v2/timeline/reps", id],
  getRepTimeline: (...args: unknown[]) => getRepTimeline(...args),
  useListReps: () => ({ data: [{ id: "me-1", name: "Annie", role: "admin", active: true }, { id: "rep-2", name: "John", role: "ae", active: true }, { id: "rep-3", name: "Old Rep", role: "sdr", active: false }] }),
}));

let location = "";
function Where() {
  location = useLocation().search;
  return null;
}

function renderPage(at = "/activity-history") {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter initialEntries={[at]}>
          <Routes>
            <Route path="/activity-history" element={<><RepHistoryPage /><Where /></>} />
          </Routes>
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );  // prettier-ignore
}

const EVENT = { id: "activity:1", kind: "call", occurred_at: "2026-11-04T10:00:00Z", title: "Call · answered", body: null, actor: null, details: {},
  account: { id: "acc-1", name: "Acme" }, prospect: { id: "p-1", name: "Dana Ace" }, deal: { id: "d-1", name: "Acme - Beacon" } };  // prettier-ignore

describe("Activity history", () => {
  beforeEach(() => {
    getRepTimeline.mockReset().mockResolvedValue({ items: [EVENT], next_cursor: null });
    me.data = { id: "me-1", is_admin: false };
  });

  it("shows a rep their own, with each record a link, and no rep picker", async () => {
    renderPage();
    expect(await screen.findByText("Call · answered")).toBeInTheDocument();
    expect(getRepTimeline.mock.calls[0][0]).toBe("me-1");
    expect(screen.getByRole("link", { name: "Acme" })).toHaveAttribute("href", "/accounts/acc-1");
    expect(screen.getByRole("link", { name: "Dana Ace" })).toHaveAttribute("href", "/prospects/p-1");
    expect(screen.getByRole("link", { name: "Acme - Beacon" })).toHaveAttribute("href", "/deals/d-1");
    expect(screen.queryByLabelText("Rep")).not.toBeInTheDocument();
  });

  it("ignores another rep in the address for a rep", async () => {
    renderPage("/activity-history?rep=rep-2");
    await screen.findByText("Call · answered");
    expect(getRepTimeline.mock.calls[0][0]).toBe("me-1");
  });

  it("lets an admin pick any rep, former ones marked, and keeps the pick and filters in the address", async () => {
    me.data = { id: "me-1", is_admin: true };
    renderPage();
    await screen.findByText("Call · answered");
    expect(screen.getByRole("option", { name: "Old Rep (former)" })).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Rep"), "rep-2");
    await waitFor(() => expect(getRepTimeline).toHaveBeenLastCalledWith("rep-2", expect.anything(), expect.anything()));
    expect(location).toContain("rep=rep-2");
    expect(screen.getByText(/John's emails, calls/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Calls" }));
    await waitFor(() => expect(location).toContain("kind=call"));
    await userEvent.click(screen.getByRole("radio", { name: "1 week" }));
    await waitFor(() => expect(location).toContain("range=7d"));
  });

  it("starts on today, and searches what's typed once typing pauses", async () => {
    renderPage();
    await screen.findByText("Call · answered");
    expect(screen.getByRole("radio", { name: "Today" })).toHaveAttribute("aria-checked", "true");
    expect(getRepTimeline.mock.calls[0][1]).toMatchObject({ from: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/) });
    await userEvent.type(screen.getByLabelText("Search history"), "Priya");
    await waitFor(() => expect(getRepTimeline).toHaveBeenLastCalledWith("me-1", expect.objectContaining({ q: "Priya" }), expect.anything()));
    await waitFor(() => expect(location).toContain("q=Priya"));
  });

  it("narrows to the account in the address, and clears it", async () => {
    renderPage("/activity-history?account=acc-1&account_name=Acme&range=all");
    await screen.findByText("Call · answered");
    expect(getRepTimeline.mock.calls[0][1]).toMatchObject({ account_id: "acc-1", from: undefined });
    await userEvent.click(screen.getByRole("button", { name: "All accounts" }));
    await waitFor(() => expect(location).not.toContain("account="));
  });
});

describe("rangeDays", () => {
  // 5 Nov 2026, 06:00 UTC is still 4 Nov in Pacific.
  const now = new Date("2026-11-05T06:00:00Z");
  it("counts days in Pacific", () => {
    expect(rangeDays("today", null, null, now)).toEqual({ from: "2026-11-04", to: null });
    expect(rangeDays("3d", null, null, now)).toEqual({ from: "2026-11-02", to: null });
    expect(rangeDays("7d", null, null, now)).toEqual({ from: "2026-10-29", to: null });
    expect(rangeDays("all", null, null, now)).toEqual({ from: null, to: null });
    expect(rangeDays("custom", "2026-09-01", "2026-09-30", now)).toEqual({ from: "2026-09-01", to: "2026-09-30" });
  });
});
