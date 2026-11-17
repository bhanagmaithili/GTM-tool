import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PagesToggle } from "./PagesTable";

const reply = (body: unknown) => vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } })));
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PagesToggle channelId="c1" /></QueryClientProvider>);
afterEach(() => vi.unstubAllGlobals());

describe("the pages of a page channel", () => {
  it("loads nothing until opened, then shows each page with its week, a real zero as 0 and a missing number as a dash", async () => {
    reply({ channel: "Pillar pages (5)", week_start: "2026-11-09", as_of: "2026-11-15", total_nonbrand_clicks: 12, reason: null,
      pages: [{ asset_id: "a1", title: "Implementation guide", url: "https://beacon.li/g", nonbrand_clicks: 12, nonbrand_impressions: 300, clicks: 20, position: 8.46 },
              { asset_id: "a2", title: "Onboarding", url: null, nonbrand_clicks: 0, nonbrand_impressions: null, clicks: null, position: null }] });
    show();
    expect(fetch).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Show pages" }));
    await waitFor(() => expect(screen.getAllByText("Implementation guide").length).toBeGreaterThan(0));
    expect(document.body.textContent).toContain("Non-brand clicks, all pages: 12");
    expect(screen.getAllByText("8.5").length).toBeGreaterThan(0);
    expect(screen.getAllByText("0").length).toBeGreaterThan(0);  // the real zero
    expect(screen.getAllByText("—").length).toBeGreaterThan(0);  // no synced number
    expect(screen.getByRole("table", { name: "Pages of this channel" })).toBeTruthy();
    expect(screen.getByRole("list", { name: "Pages of this channel (cards)" })).toBeTruthy();
  });

  it("says why there is nothing to show", async () => {
    reply({ channel: "Pillar pages (5)", week_start: null, as_of: null, total_nonbrand_clicks: null, pages: [], reason: "No page is registered under this channel yet." });
    show();
    fireEvent.click(screen.getByRole("button", { name: "Show pages" }));
    await waitFor(() => expect(screen.getByText("No page is registered under this channel yet.")).toBeTruthy());
  });
});
