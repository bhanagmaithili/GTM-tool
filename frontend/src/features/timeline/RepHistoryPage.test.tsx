import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { RepHistoryPage } from "./RepHistoryPage";
import { rangeParams } from "./repHistoryRange";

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
    expect(getRepTimeline.mock.calls[0][1]).toMatchObject({ last_days: 1 });
    await userEvent.type(screen.getByLabelText("Search history"), "P");
    await new Promise((resolve) => setTimeout(resolve, 400));
    expect(getRepTimeline).not.toHaveBeenCalledWith("me-1", expect.objectContaining({ q: "P" }), expect.anything());
    await userEvent.type(screen.getByLabelText("Search history"), "riya");
    await waitFor(() => expect(getRepTimeline).toHaveBeenLastCalledWith("me-1", expect.objectContaining({ q: "Priya" }), expect.anything()));
    await waitFor(() => expect(location).toContain("q=Priya"));
  });

  it("narrows to the account in the address, and clears it", async () => {
    renderPage("/activity-history?account=acc-1&account_name=Acme&range=all");
    await screen.findByText("Call · answered");
    expect(getRepTimeline.mock.calls[0][1]).toMatchObject({ account_id: "acc-1" });
    expect(getRepTimeline.mock.calls[0][1]).not.toHaveProperty("last_days");
    await userEvent.click(screen.getByRole("button", { name: "All accounts" }));
    await waitFor(() => expect(location).not.toContain("account="));
  });
});

describe("rangeParams", () => {
  it("leaves the days to the server, except a custom range", () => {
    expect(rangeParams("today", null, null)).toEqual({ last_days: 1 });
    expect(rangeParams("3d", null, null)).toEqual({ last_days: 3 });
    expect(rangeParams("7d", null, null)).toEqual({ last_days: 7 });
    expect(rangeParams("all", null, null)).toEqual({});
    expect(rangeParams("custom", "2026-09-01", "2026-09-30")).toEqual({ from: "2026-09-01", to: "2026-09-30" });
  });
});
