import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import type { AnalyticsScope } from "../useAnalyticsScope";
import { CampaignsTab } from "./CampaignsTab";

const row = (over: Record<string, unknown>) => ({
  key: "k",
  label: "Q4 CHRO",
  detail: null,
  sent: 120,
  replies: 9,
  positive: 4,
  negative: 2,
  other: 3,
  meetings: 2,
  meetings_at_account: 0,
  dials: 0,
  connected: 0,
  uses_calls: false,
  ...over,
});
const note = {
  replies: 9,
  classified: 6,
  meeting_window_days: 60,
  min_for_a_rate: 20,
};
const people = vi.fn();

vi.mock("@/shared/api/generated/analytics/analytics", () => ({
  useGetAnalyticsCampaignFunnel: () => ({
    data: {
      campaigns: [row({ id: "c1", active: 5 })],
      total: row({ label: "All campaigns", key: "all" }),
      no_campaign: row({ label: "No campaign", key: "no_campaign", sent: 0, replies: 0, positive: 0, negative: 0, other: 0, meetings: 3 }),
      strip: { drafts_waiting: 12, drafts_by_rep: [{ id: "u1", name: "Ada", waiting: 12 }], inboxes: 4, manual_linkedin: 7 },
      note,
    },
    isLoading: false,
    error: null,
  }),
  useGetAnalyticsCampaignDetail: () => ({
    data: undefined,
    isLoading: true,
    error: null,
  }),
  useGetAnalyticsCampaignBreakup: () => ({
    data: undefined,
    isFetching: false,
  }),
  useGetAnalyticsCampaignPeople: (...args: unknown[]) => {
    people(...args);
    return {
      data: {
        total: 1,
        people: [
          {
            enrollment_id: "e1",
            contact_id: "p1",
            name: "Ann Lee",
            account: "Acme",
            rep: "Ada",
            step: "Step 1 · Email",
            at: "2026-11-10T10:00:00",
            outcome: "positive",
          },
        ],
      },
      isLoading: false,
      error: null,
    };
  },
}));

const scope = {
  windowDays: 7,
  reps: [],
  geo: [],
  from: null,
  to: null,
} as unknown as AnalyticsScope;

function Where() {
  return <output aria-label="search">{useLocation().search}</output>;
}

function show(at = "/") {
  render(
    <TooltipProvider>
      <MemoryRouter initialEntries={[at]}>
        <CampaignsTab scope={scope} />
        <Where />
      </MemoryRouter>
    </TooltipProvider>,
  );
}

describe("Campaigns tab", () => {
  it("shows the same funnel columns for each campaign and what the small numbers mean", () => {
    show();
    for (const label of [
      "Sent",
      "Replies",
      "Positive",
      "Negative",
      "Other replies",
      "Meetings",
    ])
      expect(screen.getAllByText(label).length).toBeGreaterThan(0);
    // Calls are part of Sent now, and show as a channel line when a row is opened.
    expect(screen.queryByText("Calls")).not.toBeInTheDocument();
    expect(screen.queryByText("no calls")).not.toBeInTheDocument();
    expect(screen.getByText(/marked "few"/)).toBeInTheDocument();
    expect(screen.queryByText(/open rate/i)).not.toBeInTheDocument();
  });

  it("opens the people behind a number", async () => {
    show();
    await userEvent.click(screen.getAllByRole("button", { name: "4" })[0]);
    expect(await screen.findByText("Ann Lee")).toBeInTheDocument();
    expect(people).toHaveBeenCalledWith(
      "c1",
      expect.objectContaining({ measure: "positive", key: "all" }),
    );
  });

  it("keeps the picked campaign in the link", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: "Q4 CHRO" }));
    expect(screen.getByLabelText("search")).toHaveTextContent("?campaign=c1");
    expect(screen.queryByText("Campaigns")).not.toBeInTheDocument();
  });

  it("opens straight on the campaign a link names", () => {
    show("/?campaign=c1&window=30");
    expect(screen.queryByText("Campaigns")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Q4 CHRO" })).not.toBeInTheDocument();
  });

  it("shows the strip of what waits on people and a No campaign row for meetings no reply led to", () => {
    render(
      <TooltipProvider>
        <MemoryRouter>
          <CampaignsTab scope={scope} />
        </MemoryRouter>
      </TooltipProvider>,
    );
    expect(screen.getByTestId("campaign-strip")).toHaveTextContent("12 drafts waiting for approval");
    expect(screen.getByTestId("campaign-strip")).toHaveTextContent("4 sending inboxes");
    expect(screen.getByTestId("campaign-strip")).toHaveTextContent("7 LinkedIn steps by hand");
    expect(screen.getByText("No campaign")).toBeInTheDocument();
  });

  it("reads the No campaign row's sends, reach and replies as a dash and says why under the table", () => {
    render(
      <TooltipProvider>
        <MemoryRouter>
          <CampaignsTab scope={scope} />
        </MemoryRouter>
      </TooltipProvider>,
    );
    const cells = screen.getByText("No campaign").closest("tr")!.querySelectorAll("td");
    const text = Array.from(cells).map((c) => c.textContent);
    expect(text.filter((t) => t === "—").length).toBeGreaterThanOrEqual(6);
    expect(
      screen.getByText(/meetings no campaign reply led to; they have no replies by definition/),
    ).toBeInTheDocument();
  });
});
