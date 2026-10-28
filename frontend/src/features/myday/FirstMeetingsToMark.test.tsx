import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { FirstMeeting } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { FirstMeetingsToMark } from "./FirstMeetingsToMark";

const meeting = (over: Partial<FirstMeeting>): FirstMeeting => ({
  meeting_id: "m1",
  title: "Discovery",
  at: "2026-10-27T15:00:00Z",
  account: { id: "a1", name: "Gringotts" },
  deal: null,
  ae: { id: "ae1", name: "Pravalika" },
  sdr: { id: "sdr1", name: "Mahesh" },
  status: "waiting",
  motion: "M1",
  points: 0,
  counted: false,
  inbound: false,
  due: "2026-10-30",
  cutoff: "2026-11-03",
  qualification: null,
  ...over,
});

function show(meetings: FirstMeeting[], canAct: boolean) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter>
          <FirstMeetingsToMark meetings={meetings} now={new Date(2026, 9, 31, 10)} canAct={canAct} onMarked={() => undefined} />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

describe("FirstMeetingsToMark", () => {
  it("lists each first meeting with its SDR, its deadline and the one action to mark it", () => {
    show([meeting({}), meeting({ meeting_id: "m2", account: { id: "a2", name: "Ollivanders" }, due: "2026-11-04" })], true);
    expect(screen.getByRole("link", { name: "Gringotts" })).toHaveAttribute("href", "/meetings/m1?tab=outcome");
    expect(screen.getAllByText(/SDR Mahesh/)).toHaveLength(2);
    expect(screen.getByText(/^Was due/)).toBeInTheDocument();
    expect(screen.getByText(/^Mark by/)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Mark it" })).toHaveLength(2);
  });

  it("only shows a teammate's list to an admin opening their day", () => {
    show([meeting({})], false);
    expect(screen.getByRole("link", { name: "Gringotts" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mark it" })).not.toBeInTheDocument();
  });
});
