import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import ChannelReviewPage from "./ChannelReviewPage";
import type { MarketingReviewAnswer } from "./api";

const review: MarketingReviewAnswer = {
  period: "weekly", window_start: "2026-11-16", window_end: "2026-11-22", label: "16 Nov to 22 Nov 2026", session_id: null, notes: "", items: [], can_edit: true,
  owners: [
    {
      owner: { id: "u1", name: "Harika" },
      channels: [{
        channel_id: "c1", name: "Blog articles", motion: "Be found", state: "on_track", result_so_far: null, result_as_of: null, overdue_tasks: 1,
        tiles: [{ label: "Non-brand clicks", value: 100, target: 400, as_of: "2026-11-15T00:00:00", source: "Search Console", percent: 25 }],
        findings: [{ id: "f1", title: "Broken link", severity: "high", first_seen_at: "2026-11-10T00:00:00", flagged: false }],
        posted: [{ id: "p1", title: "Shipped post", kind: "post", posted_at: "2026-11-17T10:00:00", url: "https://x.example/p" }],
        backlog: { available: false, why: "x" }, suggestions: { available: false, why: "x" },
      }],
    },
    { owner: null, channels: [{ channel_id: "c2", name: "Podcast", motion: "Be found", state: "planned", result_so_far: null, result_as_of: null, overdue_tasks: 0, tiles: [], findings: [], posted: [], backlog: { available: false, why: "x" }, suggestions: { available: false, why: "x" } }] },
  ],
};

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/marketing/review/weekly"]}>
        <Routes><Route path="/marketing/review/:tab" element={<ChannelReviewPage />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("ChannelReviewPage", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => new Response(JSON.stringify(String(url).includes("/past") ? [] : review), { status: 200, headers: { "content-type": "application/json" } })));
  });
  afterEach(() => vi.unstubAllGlobals());

  it("groups channels by owner with results against target, findings, posted pieces and a guarded intelligence section", async () => {
    show();
    const blog = await screen.findByRole("article", { name: "Blog articles" });
    expect(screen.getAllByText("Harika").length).toBeGreaterThan(0);
    expect(screen.getByText("No owner yet", { selector: "h2" })).toBeInTheDocument();
    expect(within(blog).getByText(/25%/)).toBeInTheDocument();
    expect(within(blog).getByText("Broken link", { exact: false })).toBeInTheDocument();
    expect(within(blog).getByRole("link", { name: /Shipped post/ })).toHaveAttribute("href", "https://x.example/p");
    expect(within(blog).getAllByText("Not available yet")).toHaveLength(2);
    expect(screen.getByRole("region", { name: "Review notes" })).toBeInTheDocument();
  });

  it("shows a channel owner their own channels read-only: no Start button, no notes box", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => new Response(JSON.stringify(String(url).includes("/past") ? [] : { ...review, can_edit: false, owners: [review.owners[0]] }), { status: 200, headers: { "content-type": "application/json" } })));
    show();
    await screen.findByRole("article", { name: "Blog articles" });
    expect(screen.queryByRole("button", { name: "Start weekly reviews" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Review notes" })).not.toBeInTheDocument();
    expect(screen.getByText(/your own channels, read-only/)).toBeInTheDocument();
  });

  it("does not make a link of a posted address that is not http(s)", async () => {
    const bad = { ...review, owners: [{ ...review.owners[0], channels: [{ ...review.owners[0].channels[0], posted: [{ id: "p2", title: "Odd post", kind: "post", posted_at: "2026-11-17T10:00:00", url: "javascript:alert(1)" }] }] }] };
    vi.stubGlobal("fetch", vi.fn(async (url: string) => new Response(JSON.stringify(String(url).includes("/past") ? [] : bad), { status: 200, headers: { "content-type": "application/json" } })));
    show();
    const blog = await screen.findByRole("article", { name: "Blog articles" });
    expect(within(blog).queryByRole("link", { name: /Odd post/ })).not.toBeInTheDocument();
    expect(within(blog).getByText(/Odd post/)).toBeInTheDocument();
  });

  it("starts the repeating review tasks only when the button is pressed", async () => {
    const calls: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      calls.push(`${init?.method ?? "GET"} ${url}`);
      const body = String(url).endsWith("/start") ? { made: 2, already_running: 0, owners: 1, skipped_no_owner: 1 } : String(url).includes("/past") ? [] : review;
      return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
    }));
    show();
    await screen.findByRole("article", { name: "Blog articles" });
    expect(calls.some((c) => c.startsWith("POST"))).toBe(false); // looking starts nothing
    fireEvent.click(screen.getByRole("button", { name: "Start weekly reviews" }));
    await waitFor(() => expect(calls).toContain("POST /api/v2/marketing/review/start"));
  });
});
