import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import type { CatchUp } from "./catchUp";
import { CatchUpCard } from "./CatchUpCard";

const http = vi.hoisted(() => ({ apiFetch: vi.fn() }));
vi.mock("@/shared/api/http", async (original) => ({ ...(await original<typeof import("@/shared/api/http")>()), apiFetch: http.apiFetch }));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<typeof import("@/shared/ui")>()), toast: { success: vi.fn(), error: vi.fn() } }));

const hour = () => new Date(Date.now() - 3_600_000).toISOString();
const reported: CatchUp = {
  reported: true,
  invitations: 42,
  invitations_at: hour(),
  conversations: 1,
  conversations_at: hour(),
  version: "0.3.9",
  min_version: "0.3.9",
  monitor_on: true,
  monitor_last_at: hour(),
  open_steps: [
    { id: "s1", prospect_name: "Dana Reyes", channel: "connect", approved_at: hour(), reason: "Watchtower hasn't seen this invitation on your Sent invitations page." },
    { id: "s2", prospect_name: "Lee Park", channel: "message", approved_at: null, reason: "No message to Lee Park showed in the conversations you opened." },
  ],
};

function show(props: { userId?: string; name?: string } = {}) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <TooltipProvider>
        <CatchUpCard {...props} />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("the LinkedIn catch-up card", () => {
  beforeEach(() => {
    http.apiFetch.mockReset();
  });

  it("says what has reached the CRM and lists the steps still open, each with the reason", async () => {
    http.apiFetch.mockResolvedValue(reported);
    show();
    expect(await screen.findByText(/42 have reached the CRM, last/)).toBeInTheDocument();
    expect(screen.getByText(/1 has reached the CRM, last/)).toBeInTheDocument();
    expect(screen.getByText(/0\.3\.9 \(needs 0\.3\.9 or later\)/)).toBeInTheDocument();
    expect(screen.getByText(/on, last/)).toBeInTheDocument();
    expect(screen.getByText("2 steps still open after catch-up")).toBeInTheDocument();
    const dana = screen.getByText("Dana Reyes").closest("li") as HTMLElement;
    expect(within(dana).getByText("Connection request")).toBeInTheDocument();
    expect(within(dana).getByText(/Watchtower hasn't seen this invitation/)).toBeInTheDocument();
    expect(http.apiFetch).toHaveBeenCalledWith("/api/v2/linkedin-send/catch-up");
  });

  it("shows the catching-up state until Watchtower has reported", async () => {
    http.apiFetch.mockResolvedValue({ ...reported, reported: false, invitations: 0, conversations: 0, invitations_at: null, conversations_at: null, version: null, open_steps: [] });
    show();
    expect(await screen.findByText("Catching up", { selector: "h3, p, div" })).toBeInTheDocument();
    expect(screen.getByText(/Open LinkedIn's Sent invitations page and scroll to the bottom; click through your newest conversations/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Redo" })).toBeNull();
  });

  it("I did this on LinkedIn and Redo act on that step, then the list is read again", async () => {
    http.apiFetch.mockResolvedValueOnce(reported);
    show();
    const dana = (await screen.findByText("Dana Reyes")).closest("li") as HTMLElement;
    http.apiFetch.mockResolvedValueOnce(undefined); // the POST
    http.apiFetch.mockResolvedValueOnce({ ...reported, open_steps: [reported.open_steps[1]] }); // the read after it
    await userEvent.click(within(dana).getByRole("button", { name: "I did this on LinkedIn" }));
    await waitFor(() => expect(screen.queryByText("Dana Reyes")).toBeNull());
    expect(http.apiFetch).toHaveBeenCalledWith("/api/v2/linkedin-send/catch-up/steps/s1/mark-sent", { method: "POST" });
    expect(screen.getByText("1 step still open after catch-up")).toBeInTheDocument();

    http.apiFetch.mockResolvedValueOnce(undefined);
    http.apiFetch.mockResolvedValueOnce({ ...reported, open_steps: [] });
    await userEvent.click(screen.getByRole("button", { name: "Redo" }));
    expect(await screen.findByText("Nothing is waiting")).toBeInTheDocument();
    expect(http.apiFetch).toHaveBeenCalledWith("/api/v2/linkedin-send/catch-up/steps/s2/redo", { method: "POST" });
  });

  it("asks for another rep's by id, and names them", async () => {
    http.apiFetch.mockResolvedValue(reported);
    show({ userId: "u 1", name: "Bhavya" });
    expect(await screen.findByText("LinkedIn catch-up: Bhavya")).toBeInTheDocument();
    expect(http.apiFetch).toHaveBeenCalledWith("/api/v2/linkedin-send/catch-up?user_id=u%201");
    expect(screen.getByText(/for a step they know they sent/i)).toBeInTheDocument();
  });

  it("warns when Watchtower is older than the minimum, and says the monitor is off", async () => {
    http.apiFetch.mockResolvedValue({ ...reported, version: "0.3.8", monitor_on: false, monitor_last_at: null });
    show();
    expect(await screen.findByText(/0\.3\.8 is too old\. Update to 0\.3\.9 or later\./)).toBeInTheDocument();
    expect(screen.getByText(/off\. Switch it on in Watchtower's popup/)).toBeInTheDocument();
  });

  it("says so when it can't load", async () => {
    http.apiFetch.mockRejectedValue(new Error("down"));
    show();
    expect(await screen.findByText("LinkedIn catch-up didn't load")).toBeInTheDocument();
  });
});
