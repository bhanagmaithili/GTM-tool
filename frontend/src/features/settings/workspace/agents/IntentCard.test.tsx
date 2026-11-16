import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { IntentCard } from "./IntentCard";

const settings = { enabled: false, run_time: "01:00", timezone: "UTC", nightly_cap: 100, active_weekdays: [0], hot_every_days: 7, warm_every_days: 14, longtail_every_days: 30, client_every_days: 30, min_gap_active: 1, min_gap_other: 7, marketing_signals_enabled: false };
const view = { settings, can_edit: true, schedule_allowed: true, segments: {}, triggered: 0, triggered_by: {}, stale_flags: 0, check_failing: 0 };

function setup() {
  const puts: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) => {
    if (init?.method === "PUT") { const body = JSON.parse(String(init.body)); puts.push(body); return new Response(JSON.stringify({ ...view, settings: { ...settings, ...body } }), { status: 200, headers: { "content-type": "application/json" } }); }
    return new Response(JSON.stringify(view), { status: 200, headers: { "content-type": "application/json" } });
  }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><IntentCard /></QueryClientProvider>);
  return puts;
}

afterEach(() => vi.unstubAllGlobals());

describe("IntentCard marketing signals", () => {
  it("asks first, then saves only the switch", async () => {
    const puts = setup();
    const toggle = (await screen.findAllByRole("switch"))[0]; // the Marketing signals row comes first
    await userEvent.click(toggle);
    expect(await screen.findByText("Turn marketing signals on?")).toBeInTheDocument();
    expect(puts).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "Turn on" }));
    await waitFor(() => expect(puts).toEqual([{ marketing_signals_enabled: true }]));
  });
});
