import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { GoalsPage } from "./GoalsPage";

vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: undefined }) }));

const person = { id: "u1", name: "Raghav" };
const mk = (id: string, level: string, applies_to: string, metric_label: string, target: number) => ({
  id, level, applies_to, motion_id: null, category: null, channel_id: null, metric: "meetings", metric_label, measured: "month", measured_label: "Each month", by_date: null, owner: person, red_below: 50, orange_below: 75, target, archived: false,
  history: [{ target, effective_from: "2026-11-01", reason: null, by: person, at: "2026-11-02T00:00:00" }],
});
const goals = [mk("g1", "motion", "Be found", "Organic sessions", 50000), mk("g2", "category", "Content", "Qualified leads from the channel", 30), mk("g3", "channel", "Blog articles", "Meetings from the channel", 12)];
const options = {
  applies: { motion: [{ value: "Be found", label: "Be found" }], category: [{ value: "Content", label: "Content" }], channel: [{ value: "c1", label: "Blog articles" }] }, people: [person], levels: ["motion", "category", "channel"],
  categories: [], metrics: { meetings: "Meetings from the channel" }, measured: { month: "Each month" }, effective_from: { period_start: "Start of the current period", today: "Today", date: "A date I choose" }, red_below: 50, orange_below: 75,
};
const calls: { url: string; method: string; body: unknown }[] = [];
function fakeFetch(url: string, init?: RequestInit) {
  calls.push({ url, method: init?.method ?? "GET", body: init?.body ? JSON.parse(String(init.body)) : null });
  const body = url.endsWith("/options") ? options : url.includes("/api/v2/marketing/goals") && (init?.method ?? "GET") === "GET" ? { items: goals } : goals[0];
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } }));
}
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><GoalsPage /></MemoryRouter></QueryClientProvider>);

describe("GoalsPage", () => {
  afterEach(() => { calls.length = 0; vi.restoreAllMocks(); });

  it("lists every level's goals with the target now, the history and the colour thresholds, and says when a colour will show", async () => {
    vi.stubGlobal("fetch", vi.fn(fakeFetch));
    show();
    const motion = await screen.findByRole("region", { name: "Motion goals" });
    expect(within(motion).getByText(/Be found:/)).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Category goals" })).getByText(/Qualified leads from the channel/)).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Channel goals" })).getByText(/Blog articles:/)).toBeInTheDocument();
    expect(screen.getAllByText(/Red below 50%, orange below 75%, green from there\./)).toHaveLength(3);
    expect(screen.getByText(/A colour shows once the period's result is read in Analytics, which is not built yet/)).toBeInTheDocument();
    expect(screen.getByLabelText("Target history of Organic sessions")).toBeInTheDocument();
  });

  it("filters by what it applies to, and asks the server for a level", async () => {
    vi.stubGlobal("fetch", vi.fn(fakeFetch));
    show();
    await screen.findByRole("region", { name: "Motion goals" });
    fireEvent.change(screen.getByLabelText("Applies to"), { target: { value: "Content" } });
    expect(screen.queryByRole("region", { name: "Motion goals" })).toBeNull();
    expect(screen.getByRole("region", { name: "Category goals" })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Level"), { target: { value: "channel" } });
    await waitFor(() => expect(calls.some((c) => c.url.includes("level=channel"))).toBe(true));
  });

  it("adds a goal at any level, choosing what it applies to", async () => {
    vi.stubGlobal("fetch", vi.fn(fakeFetch));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Add a goal" }));
    fireEvent.change(await screen.findByLabelText("Level", { selector: "form select" }), { target: { value: "category" } });
    fireEvent.change(screen.getByLabelText("Applies to", { selector: "form select" }), { target: { value: "Content" } });
    fireEvent.change(screen.getByLabelText("Metric"), { target: { value: "meetings" } });
    fireEvent.change(screen.getByLabelText("Target"), { target: { value: "40" } });
    fireEvent.change(screen.getByLabelText("Measured"), { target: { value: "month" } });
    fireEvent.change(screen.getByLabelText("Owner", { selector: "form select" }), { target: { value: "u1" } });
    fireEvent.click(screen.getByRole("button", { name: "Add goal" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")!.body).toMatchObject({ level: "category", applies_to: "Content", metric: "meetings", target: 40, measured: "month", owner_user_id: "u1" });
  });

  it("shows an empty state with a way forward", async () => {
    vi.stubGlobal("fetch", vi.fn((url: string) => Promise.resolve(new Response(JSON.stringify(url.endsWith("/options") ? options : { items: [] }), { status: 200, headers: { "Content-Type": "application/json" } }))));
    show();
    expect(await screen.findByText("No goals yet")).toBeInTheDocument();
  });
});
