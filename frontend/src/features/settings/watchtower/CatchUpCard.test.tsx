import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import type { CatchUp, OpenStep, Suggestion } from "./catchUp";
import { CatchUpCard } from "./CatchUpCard";

const http = vi.hoisted(() => ({ apiFetch: vi.fn() }));
vi.mock("@/shared/api/http", async (original) => ({ ...(await original<typeof import("@/shared/api/http")>()), apiFetch: http.apiFetch }));
vi.mock("@/shared/ui", async (original) => ({ ...(await original<typeof import("@/shared/ui")>()), toast: { success: vi.fn(), error: vi.fn() } }));

const hour = () => new Date(Date.now() - 3_600_000).toISOString();
const status: CatchUp = {
  reported: true,
  version: "0.3.9",
  min_version: "0.3.9",
  running: true,
  monitor_on: true,
  monitor_last_at: hour(),
  invitations_received: 42,
  invitations_last_at: hour(),
  conversations_received: 9,
  conversations_matched: 1,
  conversations_last_at: hour(),
  backfilled: 3,
};
const dana: OpenStep = { step_id: "s1", contact_id: "c1", name: "Dana Reyes", channel: "connect", approved_at: hour(), sent_at: null, since: "2026-11-03", reason: "marked_sent_not_seen" };
const maya: Suggestion = { id: "g1", contact_id: "c9", name: "Maya Patel", company: "Northwind Traders", kind: "invite", seen_on: "2026-11-10", first_seen_at: "2026-11-11T05:00:00" };
const omar: Suggestion = { id: "g2", contact_id: "c8", name: "Omar Fall", company: null, kind: "message", seen_on: null, first_seen_at: "2026-11-11T05:00:00" };
const lee: OpenStep = { step_id: "s2", contact_id: "c2", name: "Lee Park", channel: "message", approved_at: null, sent_at: null, since: "2026-11-04", reason: "approved_not_sent" };

/** The two reads, by route, with the open list changing as the test acts. */
function server(initial: { status?: CatchUp; items?: OpenStep[]; guesses?: Suggestion[] } = {}) {
  const state = { status: initial.status ?? status, items: initial.items ?? [dana, lee], guesses: initial.guesses ?? [] };
  http.apiFetch.mockImplementation(async (url: string, options?: { method?: string }) => {
    if (options?.method === "POST" && url.includes("/suggestions/")) {
      const [, id] = /suggestions\/([^/]+)\/answer$/.exec(url) ?? [];
      state.guesses = state.guesses.filter((item) => item.id !== id);
      return undefined;
    }
    if (url.endsWith("/suggestions")) return { items: state.guesses };
    if (options?.method === "POST") {
      const [, id, action] = /catch-up\/([^/]+)\/(mark-sent|redo)$/.exec(url) ?? [];
      state.items = state.items.filter((item) => item.step_id !== id);
      return action ? undefined : Promise.reject(new Error("bad url"));
    }
    if (url.endsWith("/catch-up/open")) return { items: state.items };
    if (url.endsWith("/catch-up")) return state.status;
    throw new Error(`unexpected ${url}`);
  });
  return state;
}

function show() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <TooltipProvider>
        <CatchUpCard />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("the LinkedIn catch-up card", () => {
  beforeEach(() => {
    http.apiFetch.mockReset();
  });

  it("says what has reached the CRM and lists the steps still open, each with why", async () => {
    server();
    show();
    expect(await screen.findByText(/42 invitations on your last read, last/)).toBeInTheDocument();
    expect(screen.getByText(/9 have reached the CRM, 1 with a prospect, last/)).toBeInTheDocument();
    expect(screen.getByText(/3 LinkedIn touches on prospects/)).toBeInTheDocument();
    expect(screen.getByText(/0\.3\.9 \(needs 0\.3\.9 or later\)/)).toBeInTheDocument();
    expect(screen.getByText(/on, last/)).toBeInTheDocument();
    expect(await screen.findByText("2 steps still open after catch-up")).toBeInTheDocument();
    const row = screen.getByText("Dana Reyes").closest("li") as HTMLElement;
    expect(within(row).getByText("Connection request")).toBeInTheDocument();
    expect(within(row).getByText(/You pressed Mark sent, and Watchtower hasn't seen it on LinkedIn\. Waiting since/)).toBeInTheDocument();
    expect(within(screen.getByText("Lee Park").closest("li") as HTMLElement).getByText(/Approved, but never opened/)).toBeInTheDocument();
  });

  it("shows the catching-up state until Watchtower has reported", async () => {
    server({ status: { ...status, reported: false, version: null, running: false, monitor_on: false, monitor_last_at: null, invitations_received: 0, invitations_last_at: null, conversations_received: 0, conversations_matched: 0, conversations_last_at: null, backfilled: 0 }, items: [] });
    show();
    expect(await screen.findByText(/Open LinkedIn's Sent invitations page and scroll to the bottom; click through your newest conversations/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Redo" })).toBeNull();
  });

  it("I did this on LinkedIn and Redo act on that step and the list is read again", async () => {
    server();
    show();
    const row = (await screen.findByText("Dana Reyes")).closest("li") as HTMLElement;
    await userEvent.click(within(row).getByRole("button", { name: "I did this on LinkedIn" }));
    await waitFor(() => expect(screen.queryByText("Dana Reyes")).toBeNull());
    expect(http.apiFetch).toHaveBeenCalledWith("/api/v2/linkedin-send/catch-up/s1/mark-sent", { method: "POST" });
    expect(await screen.findByText("1 step still open after catch-up")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Redo" }));
    expect(await screen.findByText("Nothing is waiting")).toBeInTheDocument();
    expect(http.apiFetch).toHaveBeenCalledWith("/api/v2/linkedin-send/catch-up/s2/redo", { method: "POST" });
  });

  it("warns when Watchtower is older than the minimum or hasn't been heard from, and says the monitor is off", async () => {
    server({ status: { ...status, version: "0.3.8", monitor_on: false, monitor_last_at: null }, items: [] });
    show();
    expect(await screen.findByText(/0\.3\.8 is too old\. Update to 0\.3\.9 or later\./)).toBeInTheDocument();
    expect(screen.getByText(/off\. Switch it on in Watchtower's popup/)).toBeInTheDocument();
  });

  it("says so when it can't load", async () => {
    http.apiFetch.mockImplementation(async () => {
      throw new Error("down");
    });
    show();
    expect(await screen.findByText("LinkedIn catch-up didn't load")).toBeInTheDocument();
  });

  it("asks Is this them? for each suggestion, in the CRM's words, and Yes and No answer it once", async () => {
    server({ items: [], guesses: [maya, omar] });
    show();
    const row = (await screen.findByText("Maya Patel")).closest("li") as HTMLElement;
    expect(screen.getByText("Is this them?")).toBeInTheDocument();
    expect(within(row).getByText(/at Northwind Traders/)).toBeInTheDocument();
    expect(within(row).getByText(/Seen on LinkedIn on .* as a pending invitation\./)).toBeInTheDocument();
    expect(within(screen.getByText("Omar Fall").closest("li") as HTMLElement).getByText(/as a conversation\./)).toBeInTheDocument();

    await userEvent.click(within(row).getByRole("button", { name: "Yes" }));
    await waitFor(() => expect(screen.queryByText("Maya Patel")).toBeNull());
    expect(http.apiFetch).toHaveBeenCalledWith("/api/v2/linkedin-send/suggestions/g1/answer", { method: "POST", body: JSON.stringify({ answer: "yes" }) });

    await userEvent.click(screen.getByRole("button", { name: "No" }));
    await waitFor(() => expect(screen.queryByText("Is this them?")).toBeNull());
    expect(http.apiFetch).toHaveBeenCalledWith("/api/v2/linkedin-send/suggestions/g2/answer", { method: "POST", body: JSON.stringify({ answer: "no" }) });
  });

  it("shows no Is this them? list when there is nothing to confirm", async () => {
    server();
    show();
    await screen.findByText("Dana Reyes");
    expect(screen.queryByText("Is this them?")).toBeNull();
  });
});
