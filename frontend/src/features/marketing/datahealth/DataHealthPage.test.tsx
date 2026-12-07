import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import DataHealthPage from "./DataHealthPage";

vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: undefined }) }));

const report = {
  days: 7,
  since: "2026-11-24T12:00:00Z",
  total: 7,
  channels: [
    { channel: "Google Ads", group: "Paid", leads: 5, without_click_id: 2, without_utms: 0 },
    { channel: "Google", group: "Organic search", leads: 2, without_click_id: null, without_utms: null },
  ],
  to_fix: [{ title: "No click ID on 2 Google Ads leads this week", detail: "They cannot be sent back to the ad platform without one." }],
};
const fetchWith = (body: unknown, status = 200) => vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><DataHealthPage /></MemoryRouter></QueryClientProvider>);

describe("DataHealthPage", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows the paid channel's misses, 'n/a' for a channel that sends none, and what to fix", async () => {
    fetchWith(report);
    show();
    const row = (await screen.findByText("Google Ads")).closest("tr") as HTMLElement;
    expect(within(row).getByText("2 of 5")).toBeTruthy();
    expect(within(screen.getByText("Google").closest("tr") as HTMLElement).getAllByText("n/a")).toHaveLength(2);
    expect(screen.getByText("No click ID on 2 Google Ads leads this week")).toBeTruthy();
  });

  it("says plainly when nothing needs fixing", async () => {
    fetchWith({ ...report, channels: [{ channel: "Google Ads", group: "Paid", leads: 3, without_click_id: 0, without_utms: 0 }], to_fix: [] });
    show();
    expect(await screen.findByText(/Nothing to fix/)).toBeTruthy();
  });

  it("shows one plain error when the report cannot load", async () => {
    fetchWith({ detail: "no" }, 500);
    show();
    expect(await screen.findByRole("alert")).toBeTruthy();
  });

  it("the Feedback tab shows the week per platform, with n/a where the platform reports nothing, and each gap", async () => {
    const feedback = {
      week_start: "2026-11-30", week_end: "2026-12-06", budget: { approved: 2, done: 1, not_done: 1 }, pushed: { pushed: 3, accepted: 2, sent_back: 1, reached_sql: 1 },
      platforms: [{ key: "google_ads", label: "Google Ads", connected: false, built: 4, sent: 0, failed: 1, waiting: 2, accepted: null, matched: null, platform_conversions: null, crm_mqls: 3 }],
      gaps: [{ title: "Google Ads: 1 event failed", detail: "They stay in Send to platforms with the reason and Retry.", link: "/marketing/workflows/send-to-platforms?platform=google_ads" }],
    };
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => new Response(JSON.stringify(String(input).includes("/platform-sends/feedback") ? feedback : report), { status: 200, headers: { "Content-Type": "application/json" } }));
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Feedback" }));
    expect(await screen.findByText("Google Ads: 1 event failed")).toBeTruthy();
    const row = screen.getByText("Google Ads").closest("tr") as HTMLElement;
    expect(within(row).getAllByText("n/a")).toHaveLength(3);  // accepted, matched and platform conversions are blank, never zero
    expect(screen.getByText(/3 pushed, 2 accepted by an SDR, 1 sent back, 1 reached SQL/)).toBeTruthy();
  });
});
