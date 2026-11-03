import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { WatchList, WatchProfileView } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { WatchListCard } from "./WatchListCard";

const api = vi.hoisted(() => ({ data: null as WatchList | null }));
vi.mock("@/shared/api/generated/linkedin-watch/linkedin-watch", () => ({
  useGetLinkedinWatchList: () => ({ data: api.data, isLoading: false, error: null }),
  getGetLinkedinWatchListQueryKey: () => ["watch"],
  addLinkedinWatchProfile: vi.fn(), editLinkedinWatchProfile: vi.fn(), archiveLinkedinWatchProfile: vi.fn(), setLinkedinWatchReader: vi.fn(),
}));
vi.mock("@/shared/api/generated/team/team", () => ({ useListTeamMembers: () => ({ data: [{ id: "r", name: "Rakesh Vaddadi", role: "superadmin" }] }) }));

const profile = (index: number, change: Partial<WatchProfileView> = {}): WatchProfileView => ({
  id: `p${index}`, name: `Person ${index}`, profile_url: `https://www.linkedin.com/in/person-${index}/`, type: "competitor", company: "Rocketlane", notes: null, active: true, archived: false,
  last_checked_at: null, last_status: null, posts_7d: 0, created_at: "2026-11-03T10:00:00Z", created_by: null, ...change,
});

function show(change: Partial<WatchList> = {}) {
  api.data = {
    profiles: [...Array.from({ length: 10 }, (_, index) => profile(index)), profile(10, { active: false, name: "Paused one" })], active: 10, max_active: 10,
    reader: { id: "r", name: "Rakesh Vaddadi" }, reader_last_report_at: null, reader_stale: true, history: [{ at: "2026-11-03T10:00:00Z", who: "Annie Gupta", said: "paused Paused one" }], ...change,
  };
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <WatchListCard />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("LinkedIn watch list", () => {
  it("says 10 of 10 active and won't let an eleventh be switched on", () => {
    show();
    expect(screen.getByText("10 of 10 active")).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Resume Paused one" })).toBeDisabled();
    expect(screen.getByText("Annie Gupta paused Paused one")).toBeInTheDocument();
  });

  it("says when the reader's Watchtower hasn't reported", () => {
    show();
    expect(screen.getByText(/hasn't reported yet/)).toBeInTheDocument();
  });
});
