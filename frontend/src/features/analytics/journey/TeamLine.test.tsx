import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { TeamLine as Line } from "@/shared/api/generated/model";
import type { AnalyticsScope } from "../useAnalyticsScope";
import { TooltipProvider } from "@/shared/ui";
import { TeamLine } from "./TeamLine";

const line: Line = {
  accounts_touched: 60, reached: 120, calls: 40, connected: 9, emails: 300, email_replies: 20, email_positive: 6, email_negative: 4, linkedin_connects: 80, accepted: 30,
  linkedin_messages: 50, linkedin_replies: 10, linkedin_positive: 3, linkedin_negative: 2, responded: 35, responded_positive: 12, responded_negative: 8, meetings: 5,
};
const scope = { windowDays: 7, from: "", to: "", reps: [], geo: [] } as unknown as AnalyticsScope;

describe("TeamLine", () => {
  it("says the whole funnel in one line and opens each number's list", async () => {
    const openKind = vi.fn();
    const openMeetings = vi.fn();
    render(<MemoryRouter><TooltipProvider><TeamLine line={line} scope={scope} openKind={openKind} openMeetings={openMeetings} /></TooltipProvider></MemoryRouter>);
    expect(screen.getByTestId("team-line").textContent).toMatch(/Touched 60 accounts; reached 120 people; 40 calls \(9 connected\); 300 emails \(20 answered: 6 positive, 4 negative, 10 other\); 80 LinkedIn connects \(30 accepted\); 50 messages \(10 answered: 3 positive, 2 negative, 5 other\); 35 answered: 12 positive, 8 negative, 15 other; 5 meetings\./);
    expect(screen.getByRole("link", { name: "60" }).getAttribute("href")).toContain("drill=team_touched");
    expect(screen.getByRole("link", { name: "120" }).getAttribute("href")).toContain("drill=team_people_reached");
    await userEvent.click(screen.getByRole("button", { name: "9" }));
    expect(openKind).toHaveBeenCalledWith({ kind: "calls", title: "Connected calls", connected: true });
    await userEvent.click(screen.getByRole("button", { name: "6" }));
    expect(openKind).toHaveBeenCalledWith({ kind: "email_replies", title: "Positive email replies", tone: "positive" });
    await userEvent.click(screen.getByRole("button", { name: "5" }));
    expect(openMeetings).toHaveBeenCalled();
  });
});
