import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ChannelGoalsCard } from "./ChannelGoalsCard";

const goal = {
  id: "g1", level: "channel", applies_to: "Blog articles", channel_id: "c1", metric: "organic_sessions", metric_label: "Organic sessions", measured: "month", measured_label: "Each month", by_date: null,
  owner: { id: "u1", name: "Raghav" }, red_below: 50, orange_below: 75, target: 1500, archived: false,
  history: [{ target: 1000, effective_from: "2026-09-01", reason: null, by: { id: "u1", name: "Raghav" }, at: "2026-09-01T00:00:00" }, { target: 1500, effective_from: "2026-11-01", reason: "Raised after Q3", by: { id: "u1", name: "Raghav" }, at: "2026-11-02T00:00:00" }],
};
const data = {
  category: "Content",
  output: { label: "2 per week", units: 2, period: "week", publish_days: ["Mon", "Thu"], create_ahead_weeks: 2, starts_on: "2026-12-01", ends_on: null, skip_holidays: true, new_flow: false },
  channel_goals: [goal],
  counts_toward: [{ ...goal, id: "g2", level: "motion", applies_to: "Be found", metric: "qualified_leads", metric_label: "Qualified leads from the channel", target: 80, owner: { id: "u2", name: "Rakesh" } }],
};
const options = { levels: [], categories: [], metrics: { organic_sessions: "Organic sessions", meetings: "Meetings from the channel" }, measured: { week: "Each week", month: "Each month" }, effective_from: { period_start: "Start of the current period", today: "Today", date: "A date I choose" }, red_below: 50, orange_below: 75 };

const calls: { url: string; method: string; body: unknown }[] = [];
function fakeFetch(url: string, init?: RequestInit) {
  calls.push({ url, method: init?.method ?? "GET", body: init?.body ? JSON.parse(String(init.body)) : null });
  const body = url.includes("/by-channel/") ? data : url.endsWith("/options") ? options : goal;
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } }));
}
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ChannelGoalsCard channelId="c1" people={[{ id: "u1", name: "Raghav" }]} /></QueryClientProvider>);

describe("ChannelGoalsCard", () => {
  afterEach(() => { calls.length = 0; vi.restoreAllMocks(); });

  it("shows the output goal read only, the result goals with their history, and the higher goals that count the channel", async () => {
    vi.stubGlobal("fetch", vi.fn(fakeFetch));
    show();
    expect(await screen.findByText(/2 per week · on Mon, Thu · slots made 2 weeks ahead · from 1 Dec 2026/)).toBeInTheDocument();
    expect(screen.getByText(/The new flow is off for this channel, so no slots are made/)).toBeInTheDocument();
    expect(screen.getByText(/Organic sessions/, { selector: "strong" })).toBeInTheDocument();
    expect(screen.getByLabelText("Target history of Organic sessions").textContent).toContain("1500 from 1 Nov 2026: Raised after Q3 (Raghav)");
    expect(screen.getByLabelText("Target history of Organic sessions").textContent).toContain("1000 from 1 Sept 2026");
    expect(screen.getByText(/Be found: Qualified leads from the channel, 80 each month/)).toBeInTheDocument();
    expect(screen.getByText(/this channel is in Content/)).toBeInTheDocument();
  });

  it("changes a target by adding a new one from a chosen start, never editing the old", async () => {
    vi.stubGlobal("fetch", vi.fn(fakeFetch));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Change target" }));
    fireEvent.change(screen.getByLabelText("New target"), { target: { value: "2000" } });
    fireEvent.change(screen.getByLabelText("Effective from"), { target: { value: "today" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "More budget" } });
    fireEvent.click(screen.getByRole("button", { name: "Save target" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    const post = calls.find((c) => c.method === "POST")!;
    expect(post.url).toBe("/api/v2/marketing/goals/g1/targets");
    expect(post.body).toEqual({ target: 2000, effective_from: "today", effective_date: null, reason: "More budget" });
  });

  it("adds a result goal on this channel with the owner and refuses a pieces-per-period goal by not offering it", async () => {
    vi.stubGlobal("fetch", vi.fn(fakeFetch));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Add a goal" }));
    expect(await screen.findByText(/Pieces per period is a channel.s output goal, set on the channel/)).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /pieces/i })).toBeNull();
    fireEvent.change(await screen.findByLabelText("Metric"), { target: { value: "meetings" } });
    fireEvent.change(screen.getByLabelText("Target"), { target: { value: "12" } });
    fireEvent.change(screen.getByLabelText("Measured"), { target: { value: "month" } });
    fireEvent.change(screen.getByLabelText("Owner"), { target: { value: "u1" } });
    fireEvent.click(screen.getByRole("button", { name: "Add goal" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")!.body).toMatchObject({ level: "channel", applies_to: "c1", metric: "meetings", target: 12, measured: "month", owner_user_id: "u1", effective_from: "period_start" });
  });

  it("says there is no access when the server answers 403, and a plain line for any other failure", async () => {
    const answer = (status: number) => vi.fn(() => Promise.resolve(new Response(JSON.stringify({ title: "Failed" }), { status, headers: { "Content-Type": "application/problem+json" } })));
    vi.stubGlobal("fetch", answer(403));
    const inRouter = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ChannelGoalsCard channelId="c1" people={[]} /></MemoryRouter></QueryClientProvider>);
    const first = inRouter();
    expect(await screen.findByText("You do not have access to this page")).toBeInTheDocument();
    first.unmount();
    vi.stubGlobal("fetch", answer(500));
    inRouter();
    expect(await screen.findByText("Couldn't load the goals.")).toBeInTheDocument();
  });
});
