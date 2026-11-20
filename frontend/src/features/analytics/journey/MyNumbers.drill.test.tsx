import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import type { AnalyticsScope } from "../useAnalyticsScope";
import { MyNumbers } from "./MyNumbers";

vi.mock("../campaigns/CampaignsTab", () => ({ CampaignsTab: () => <p>Funnel here</p> }));

const h = vi.hoisted(() => ({ mine: null as unknown }));

vi.mock("@/shared/api/generated/analytics/analytics", () => ({
  useGetAnalyticsMine: () => ({ data: h.mine }),
  useGetAnalyticsTeamActivity: () => ({ data: undefined, isLoading: false, isError: false }),
  useGetAnalyticsMineActivity: () => ({ data: { total: 1, all_total: 1, offset: 0, limit: 200, items: [{ at: "2026-11-10T10:00:00", channel: "call", kind: "call", person: "Pat Lee", account: "First Co", outcome: "connected" }] } }),
}));

const scope: AnalyticsScope = { windowDays: 7, from: "", to: "", reps: [], geo: [] };
const step = (key: string, label: string, count: number) => ({ key, label, group: "G", count, trust: "solid", trust_note: `${label} definition`, now: null, to: "/sales-analytics/activity" });

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter>
          <MyNumbers scope={scope} />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("every count on My numbers opens what it counts", () => {
  beforeEach(() => {
    h.mine = {
      role: "ae",
      activity: { reached: 5, responded: 0, positive: 0, negative: 0, calls: 3, connected: 1, emails: 0, linkedin: 5, linkedin_connects: 3, linkedin_messages: 2, accepted: 1, new_meetings: 2, booked: 2, demos: 1 },
      targets: {}, waiting: [], deals: [], accounts: 0, accounts_parked: 0, accounts_with_deal: 0, people: 0, people_mailable: 0, people_verified: 0, people_phone: 0,
      steps: [step("reached", "Reached", 4), step("responded", "Responded", 0), step("won", "Won", 1)],
      attainment: { quota: 100, closed: 10, attainment: 10, pipeline: 300, pipeline_goal: 300, coverage: 100 },
    };
  });

  it("links tiles and steps to their lists and leaves a zero as text", () => {
    show();
    expect(screen.getByText("People reached").closest("a")).toHaveAttribute("href", "/prospects?mine=0&drill=people_reached&drill_days=7");
    expect(screen.getByText("New meetings").closest("a")).toHaveAttribute("href", "/deals?mine=0&view=table&drill=new_meetings&drill_days=7");
    expect(screen.getByText("Responded", { selector: "span.truncate" }).closest("a")).toBeNull();
    expect(screen.getByRole("link", { name: "Reached" })).toHaveAttribute("href", "/accounts?mine=0&drill=reached&drill_days=7");
    expect(screen.getByRole("link", { name: "Won" })).toHaveAttribute("href", "/deals?mine=0&view=table&drill=won&drill_days=7");
    expect(screen.queryByRole("link", { name: "Responded" })).toBeNull();
    expect(screen.getByText("Qualified pipeline").closest("a")).toHaveAttribute("href", "/deals?mine=0&view=table&plan=pipeline_this&plan_period=quarter");
    expect(screen.getByText("Coverage").closest("a")).toHaveAttribute("href", "/deals?mine=0&view=table&plan=pipeline_next&plan_period=quarter");
  });

  it("opens the calls behind the Calls tile, and keeps the emails tile plain at zero", async () => {
    show();
    expect(screen.getByText("Emails").closest("button")).toBeNull();
    const tile = screen.getByText("Calls", { selector: "span.truncate" }).closest("div") as HTMLElement;
    await userEvent.click(within(tile).getAllByRole("button")[0]); // the figure opens the list; the "connected" line under it opens just the connected ones
    expect(await screen.findByText("Calls · Last 7 days: 1")).toBeInTheDocument();
    expect(screen.getByText("Pat Lee · First Co")).toBeInTheDocument();
  });

  it("shows LinkedIn connection requests with accepted beneath, and messages, each opening its list", async () => {
    show();
    expect(screen.getByText("1 accepted")).toBeInTheDocument();
    expect(screen.getByText("LinkedIn messages")).toBeInTheDocument();
    await userEvent.click(screen.getByText("LinkedIn connects").closest("button") as HTMLElement);
    expect(await screen.findByText(/LinkedIn connection requests · Last 7 days/)).toBeInTheDocument();
  });

  it("puts the outreach funnel under a Your outreach heading", () => {
    show();
    expect(screen.getByRole("heading", { name: /Your outreach/ })).toBeInTheDocument();
    expect(screen.getByText("Funnel here")).toBeInTheDocument();
  });

  it.each(["ae", "sdr"])("opens the Calls list and the Responded panel from a click on the card's own '>' glyph, for an %s", async (role) => {
    h.mine = { ...(h.mine as object), role, activity: { ...((h.mine as { activity: object }).activity), calls: 42, connected: 3, responded: 2, positive: 1, negative: 0 } };
    show();
    const card = (label: string) => screen.getByText(label, { selector: "span.truncate" }).closest("div") as HTMLElement;
    const glyph = (label: string) => card(label).querySelector("svg") as SVGElement;
    expect(glyph("Calls")).toBeTruthy();
    await userEvent.click(glyph("Calls"));
    expect(await screen.findByText("Calls · Last 7 days: 1")).toBeInTheDocument();
    await userEvent.click(glyph("Responded"));
    expect(await screen.findByText(/^Everyone who answered · You/)).toBeInTheDocument();
    expect(screen.getByText(/2 answered: 1 positive, 0 negative, 1 other/)).toBeInTheDocument();
  });
});
