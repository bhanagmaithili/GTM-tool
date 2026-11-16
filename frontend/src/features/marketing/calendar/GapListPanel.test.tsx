import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { GapListPanel } from "./GapListPanel";

const state = vi.hoisted(() => ({ list: {} as Record<string, unknown>, made: [] as unknown[], uploads: [] as unknown[] }));
vi.mock("@/shared/api/generated/marketing-gaps/marketing-gaps", () => ({
  useListMarketingGaps: () => state.list,
  getListMarketingGapsQueryKey: () => ["gaps"],
  useMakeMarketingGapBrief: () => ({ isPending: false, mutateAsync: async (v: unknown) => state.made.push(v) }),
  useUploadSearchConsoleRows: () => ({ isPending: false, mutateAsync: async (v: { data: { preview: boolean } }) => (state.uploads.push(v), { kind: "query", rows_total: 9, rows_stored: 8, gaps: 3, bad: [{ line: 9 }], preview: v.data.preview }) }),
}));
vi.mock("@/shared/api/generated/marketing-briefs/marketing-briefs", () => ({ getListMarketingBriefsQueryKey: () => ["b"], getGetMarketingCalendarQueryKey: () => ["c"] }));

const row = { kind: "query", text: "ai implementation tools", impressions: 400, clicks: 10, ctr: 0.025, position: 12.4, reason: "position_8_30", channel: "SEO", owner: "Vinay", brief_id: null };
const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <GapListPanel />
    </QueryClientProvider>,
  );

describe("GapListPanel", () => {
  beforeEach(() => {
    state.made = [];
    state.uploads = [];
  });

  it("shows each gap with its numbers and makes a brief once", async () => {
    state.list = { isError: false, isLoading: false, data: { items: [row, { ...row, text: "done one", impressions: 90, brief_id: "b1" }], as_of: "2026-11-15", stale_days: 1, has_queries: true, has_pages: false } };
    show();
    expect(screen.getByText(/400 impressions · position 12.4 · CTR 2.5% · Position 8 to 30 · Vinay/)).toBeInTheDocument();
    expect(screen.getByText("Brief made")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Make brief for ai implementation tools" }));
    await waitFor(() => expect(state.made).toEqual([{ data: { kind: "query", text: "ai implementation tools" } }]));
  });

  it("checks a file first and stores only after Store", async () => {
    state.list = { isError: false, isLoading: false, data: { items: [], as_of: null, stale_days: null, has_queries: false, has_pages: false } };
    show();
    expect(screen.getByText("No Search Console file yet")).toBeInTheDocument();
    const file = new File(["Query,Clicks,Impressions,CTR,Position\n"], "q.csv", { type: "text/csv" });
    fireEvent.change(screen.getByLabelText("Queries or Pages CSV"), { target: { files: [file] } });
    fireEvent.click(screen.getByRole("button", { name: "Check file" }));
    expect(await screen.findByText(/Queries: 9 rows read, 3 are gaps, 1 could not be read \(first: line 9\)/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Store 8 rows" }));
    await waitFor(() => expect(state.uploads).toHaveLength(2));
    expect((state.uploads[0] as { data: { preview: boolean } }).data.preview).toBe(true);
    expect((state.uploads[1] as { data: { preview: boolean } }).data.preview).toBe(false);
  });

  it("stays out of the way when the server refuses", () => {
    state.list = { isError: true, isLoading: false };
    const { container } = show();
    expect(container).toBeEmptyDOMElement();
  });
});
