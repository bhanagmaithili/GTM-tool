import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { TimelineEvent, TimelinePage } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { Timeline, type TimelineKind } from "./Timeline";

const event = (overrides: Partial<TimelineEvent>): TimelineEvent => ({
  id: "activity:1", kind: "email", occurred_at: "2026-10-28T10:00:00Z", title: "Pilot", body: null, actor: null, prospect: null, deal: null, details: {},
  ...overrides,
});  // prettier-ignore

const EMAIL = event({ body: `Hi Dana,\n${"We'd love to show you the pilot. ".repeat(30)}\nThe end, Riley\n\nOn Mon, 27 Oct 2026, Dana <dana@appian.com> wrote:\n> Send me the deck`, details: { email_from: "riley@beacon.li", email_to: "dana@appian.com", email_cc: "priya@appian.com" } });
const CALL = event({ id: "activity:2", kind: "call", title: "Call · connected", details: { recording_url: "https://calls.example/1" } });

function renderTimeline(fetchPage: (cursor: string | undefined, kinds: TimelineKind[]) => Promise<TimelinePage>) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter>
          <Timeline queryKey={["timeline"]} fetchPage={(cursor, kinds) => fetchPage(cursor, kinds)} empty={{ title: "No activity yet", description: "" }} />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("Timeline", () => {
  it("asks for only the kinds picked, and All clears them", async () => {
    const fetchPage = vi.fn(async (_cursor: string | undefined, kinds: TimelineKind[]) => ({ items: kinds.includes("call") ? [CALL] : [EMAIL, CALL], next_cursor: null }));
    renderTimeline(fetchPage);
    await screen.findByText("Pilot");
    await userEvent.click(screen.getByRole("button", { name: "Calls" }));
    await waitFor(() => expect(fetchPage).toHaveBeenLastCalledWith(undefined, ["call"]));
    expect(screen.getByRole("button", { name: "Calls" })).toHaveAttribute("aria-pressed", "true");
    expect(await screen.findByRole("link", { name: "Call recording" })).toHaveAttribute("href", "https://calls.example/1");
    await userEvent.click(screen.getByRole("button", { name: "Emails" }));
    await waitFor(() => expect(fetchPage).toHaveBeenLastCalledWith(undefined, ["call", "email"]));
    await userEvent.click(screen.getByRole("button", { name: "All" }));
    await waitFor(() => expect(fetchPage).toHaveBeenLastCalledWith(undefined, []));
  });

  it("shows who an email went to, all of a long one, and its history a click away", async () => {
    renderTimeline(async () => ({ items: [EMAIL], next_cursor: null }));
    const recipients = await screen.findByText((_, element) => element?.tagName === "P" && Boolean(element.textContent?.startsWith("From")));
    expect(recipients).toHaveTextContent("From riley@beacon.li · To dana@appian.com · Cc priya@appian.com");
    expect(screen.getByText(/The end, Riley/)).toBeInTheDocument();
    expect(screen.queryByText(/Send me the deck/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show earlier messages" }));
    expect(screen.getByText(/Send me the deck/)).toBeInTheDocument();
  });

  it("says when nothing matches the kinds picked", async () => {
    renderTimeline(async (_cursor, kinds) => ({ items: kinds.length ? [] : [EMAIL], next_cursor: null }));
    await screen.findByText("Pilot");
    await userEvent.click(screen.getByRole("button", { name: "Meetings" }));
    expect(await screen.findByText("Nothing of these kinds")).toBeInTheDocument();
  });
});
