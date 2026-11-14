import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import SalesReviewPage from "./SalesReviewPage";

const api = vi.hoisted(() => ({
  review: vi.fn(),
  remember: vi.fn(),
  activity: vi.fn(),
}));
vi.mock("@/shared/api/generated/sales-review/sales-review", () => ({
  useGetReview: (tab: string, params?: object) => api.review(tab, params),
  useRememberWindow: () => ({ mutate: api.remember }),
  useGetReviewNotes: () => ({
    data: [
      {
        id: "n1",
        title: "Weekly sales review",
        received_at: "2026-11-13T17:30:00",
        provider: "gemini",
        unmatched: true,
        client: false,
        reviewed: false,
        group: "likely",
      },
    ],
    isLoading: false,
  }),
  usePastReviews: () => ({ data: [] }),
  useGetReviewSession: () => ({ data: undefined }),
  useRememberUsualMeeting: () => ({ mutate: vi.fn(), isPending: false }),
  useAddItem: () => ({ mutate: vi.fn(), isPending: false, isError: false }),
  useStartReview: () => ({
    mutate: (_: unknown, options: { onSuccess: (value: unknown) => void }) =>
      options.onSuccess({
        id: "s1",
        title: "Weekly sales review",
        taken_on: "2026-11-13",
        people: [{ id: "u1", name: "Ada" }],
        items: [
          {
            id: "i1",
            owner_user_id: "u1",
            owner_name: "Ada",
            text: "Send the pricing",
            status: "suggested",
          },
        ],
      }),
    isPending: false,
    isError: false,
  }),
  useDecideItem: () => ({
    mutate: (
      variables: { data: { status: string } },
      options: { onSuccess: (value: unknown) => void },
    ) =>
      options.onSuccess({
        id: "i1",
        owner_user_id: "u1",
        owner_name: "Ada",
        text: "Send the pricing",
        status: variables.data.status,
      }),
    isPending: false,
    isError: false,
  }),
}));
vi.mock("@/shared/api/generated/analytics/analytics", () => ({
  useGetAnalyticsActivity: (params: object) => api.activity(params),
}));

const rep = (fields: object = {}) => ({
  id: "u1",
  name: "Ada",
  role: "ae",
  reached: 5,
  responded: 3,
  email_replies: 2,
  positive: 1,
  negative: 0,
  calls: 40,
  connected: 10,
  emails: 30,
  linkedin: 12,
  accepted: 4,
  meetings: 3,
  new_meetings: 1,
  booked: 2,
  demos: 1,
  qualified: 1,
  overdue: 0,
  drafts: 0,
  ...fields,
});
const review = {
  window: {
    kind: "last_7_days",
    label: "Last 7 days",
    start: "2026-11-04",
    end: "2026-11-10",
    options: [
      ["last_7_days", "Last 7 days"],
      ["last_5_business_days", "Last 5 business days"],
      ["last_week", "Last week (Mon to Sun)"],
    ],
    remembered: "last_7_days",
  },
  targets: [
    { user_id: "u1", plan_role: "ae", target: 4, per: "week", count: null },
  ],
  likely: [
    {
      id: "d1",
      name: "Acme - Beacon",
      ae: { id: "u1", name: "Ada" },
      value: 50000,
      currency: "USD",
      stage: "poc_wip",
      stage_label: "POC WIP",
      days_in_stage: 12,
      state: "engaged",
      state_label: "Engaged",
      trend: "up",
      last_rep_at: null,
      last_client_at: null,
      close_date: null,
      forecast: "commit",
      momentum: "on_track",
      flags: ["no buyer"],
      sentiment: null,
      score: 11.5,
      reasons: ["+8 stage", "+3 engagement: engaged"],
      always: true,
    },
  ],
  pipeline: [
    {
      ae: { id: "u1", name: "Ada" },
      deals: 2,
      value: 100000,
      past_limit: 1,
      moved: 1,
      items: [
        {
          id: "d1",
          name: "Late Co - Beacon",
          account: "Late Co",
          stage: "poc_wip",
          stage_label: "POC WIP",
          value: 60000,
          currency: "USD",
          days_in_stage: 30,
          past_limit: true,
          next_step: "Send the SOW",
        },
        {
          id: "d2",
          name: "Fresh Co - Beacon",
          account: "Fresh Co",
          stage: "poc_wip",
          stage_label: "POC WIP",
          value: 40000,
          currency: "USD",
          days_in_stage: 3,
          past_limit: false,
          next_step: null,
        },
      ],
      stages: [
        {
          stage: "poc_wip",
          label: "POC WIP",
          deals: 2,
          avg_days: 17,
          limit_days: 20,
          past_limit: 1,
          value: 100000,
        },
      ],
    },
  ],
  speed: [
    {
      from_stage: "demo_done",
      to_stage: "qualified_lead",
      label: "Demo done to qualified lead",
      team: { who: null, moved: 3, median_days: 8 },
      reps: [{ who: { id: "u1", name: "Ada" }, moved: 3, median_days: 8 }],
    },
  ],
  notes: [
    "LinkedIn replies are not recorded yet, so conversations leave them out for now.",
  ],
};

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter>
          <SalesReviewPage />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("the weekly sales review", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.review.mockReturnValue({ data: review, isLoading: false, error: null });
    api.activity.mockReturnValue({
      data: {
        aes: [rep()],
        sdrs: [rep({ id: "u2", name: "Sam", role: "sdr" })],
        others: [],
      },
      isLoading: false,
      error: null,
    });
  });

  it("shows each rep's week against the plan's target, then the deals most likely to close with their reasons", () => {
    show();
    expect(api.activity).toHaveBeenCalledWith({
      from_date: "2026-11-04",
      to_date: "2026-11-10",
    }); // the same days Analytics would be asked for
    expect(screen.getByText("4 a week")).toBeInTheDocument();
    expect(screen.getByText("Acme - Beacon")).toBeInTheDocument();
    expect(screen.getByText(/\+8 stage/)).toBeInTheDocument();
    expect(screen.getByText(/no buyer/)).toBeInTheDocument();
    expect(screen.getByText("Demo done to qualified lead")).toBeInTheDocument();
    expect(
      screen.getByText(/LinkedIn replies are not recorded yet/),
    ).toBeInTheDocument();
  });

  it("remembers the window that was picked, and the monthly tab asks for its own", () => {
    show();
    fireEvent.change(screen.getByRole("combobox", { name: "Window" }), {
      target: { value: "last_week" },
    });
    expect(api.remember).toHaveBeenCalledWith(
      { tab: "weekly", data: { kind: "last_week" } },
      expect.anything(),
    );
    fireEvent.click(screen.getByRole("radio", { name: "Monthly" }));
    expect(api.review).toHaveBeenLastCalledWith("monthly", undefined);
  });

  it("picks the review call's notes and approves a suggested action", () => {
    show();
    fireEvent.click(
      screen.getByRole("button", { name: /Show review meeting summary/ }),
    );
    fireEvent.click(
      screen.getByText(/Weekly sales review/, { selector: "span" }),
    );
    expect(screen.getByDisplayValue("Send the pricing")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(screen.getByText("approved")).toBeInTheDocument();
  });

  it("shows the rest of the pipeline as a table with totals and opens an AE's deals", () => {
    show();
    const table = screen
      .getByText("Open deals")
      .closest("table") as HTMLElement;
    expect(within(table).getByText("Total")).toBeInTheDocument();
    expect(screen.queryByText("Send the SOW")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Show deals of Ada/ }));
    expect(screen.getByText("Late Co - Beacon")).toBeInTheDocument();
    expect(screen.getByText("Send the SOW")).toBeInTheDocument();
    expect(screen.getByText("None set")).toBeInTheDocument();
  });

  it("adds an action item from the page without picking a note", () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: /Add action item/ }));
    expect(screen.getByLabelText("Add action item")).toBeInTheDocument();
    expect(
      screen.getByText(/With a person picked it is approved now/),
    ).toBeInTheDocument();
  });
});
