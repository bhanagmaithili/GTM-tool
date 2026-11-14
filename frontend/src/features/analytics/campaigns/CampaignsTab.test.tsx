import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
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

function show() {
  render(
    <TooltipProvider>
      <MemoryRouter>
        <CampaignsTab scope={scope} />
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
      "Calls",
    ])
      expect(screen.getAllByText(label).length).toBeGreaterThan(0);
    expect(screen.getAllByText("no calls").length).toBeGreaterThan(0);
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
});
