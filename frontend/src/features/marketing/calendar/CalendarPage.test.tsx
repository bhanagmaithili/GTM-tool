import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import CalendarPage from "./CalendarPage";

const state = vi.hoisted(() => ({ calendar: {} as Record<string, unknown>, made: [] as unknown[] }));
vi.mock("@/shared/api/generated/marketing-briefs/marketing-briefs", () => ({
  useGetMarketingCalendar: () => state.calendar,
  getGetMarketingCalendarQueryKey: () => ["cal"],
  getListMarketingBriefsQueryKey: () => ["briefs"],
  useCreateMarketingBrief: () => ({ isPending: false, mutateAsync: vi.fn() }),
  useMakeMarketingBriefTask: () => ({ isPending: false, mutateAsync: async (v: unknown) => state.made.push(v) }),
}));
vi.mock("@/shared/api/generated/marketing-campaigns/marketing-campaigns", () => ({
  useListMarketingCampaigns: () => ({ data: { items: [] } }),
  getListMarketingCampaignsQueryKey: () => ["campaigns"],
  useCreateMarketingCampaign: () => ({ isPending: false, mutateAsync: vi.fn() }),
  useMakeMarketingCampaignLink: () => ({ isPending: false, mutateAsync: vi.fn() }),
}));
vi.mock("@/shared/api/generated/tasks/tasks", () => ({ useListPrograms: () => ({ data: [] }) }));
vi.mock("@/shared/api/generated/marketing-assets/marketing-assets", () => ({ useListMarketingAssets: () => ({ data: { kinds: [] } }) }));

const item = { kind: "planned_asset", on: "2026-12-10", title: "Big Book landing page", program: "A", channel: "web", status: "planned", owner_id: null, brief_id: "b1", asset_id: "a1", url: null };

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CalendarPage />
    </QueryClientProvider>,
  );
}

describe("CalendarPage", () => {
  beforeEach(() => {
    state.made = [];
  });

  it("lists a brief on its day and turns it into a task", async () => {
    state.calendar = { isError: false, isLoading: false, data: { items: [item], undated: 2 } };
    show();
    expect(screen.getByText("Big Book landing page")).toBeInTheDocument();
    expect(screen.getByText("Planned asset")).toBeInTheDocument();
    expect(screen.getByText(/2 briefs with no due date/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Make task" }));
    await waitFor(() => expect(state.made).toEqual([{ briefId: "b1" }]));
  });

  it("shows an empty state, the add form, and the refusal for other roles", () => {
    state.calendar = { isError: false, isLoading: false, data: { items: [], undated: 0 } };
    show();
    expect(screen.getByText("Nothing planned in this window")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add brief" }));
    expect(screen.getByRole("form", { name: "Add brief" })).toBeInTheDocument();
  });

  it("says who the calendar is for when the server refuses", () => {
    state.calendar = { isError: true, isLoading: false, data: undefined };
    show();
    expect(screen.getByText("The calendar is for the marketing team")).toBeInTheDocument();
  });
});
