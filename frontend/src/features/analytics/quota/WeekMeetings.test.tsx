import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { WeeklyLine, WeeklyTeam } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { TeamWeek, WeekStrip } from "./WeekMeetings";

const line = (fields: Partial<WeeklyLine> = {}): WeeklyLine => ({
  person: { id: "u1", name: "Ada" },
  plan_role: "ae",
  week_label: "Week of 9 Nov",
  week_start: "2026-11-09",
  week_end: "2026-11-15",
  count: 2,
  target: 4,
  remaining: 2,
  days_left: 3,
  met: false,
  list_kind: "qualified",
  ...fields,
});
const wrap = (node: React.ReactNode) =>
  render(
    <TooltipProvider>
      <MemoryRouter>{node}</MemoryRouter>
    </TooltipProvider>,
  );

describe("the week's qualified meetings", () => {
  it("shows the count against the weekly target, what is left, and opens the list for that week", () => {
    wrap(<WeekStrip line={line()} />);
    const figure = screen.getByRole("link", { name: "2 of 4" });
    expect(figure.getAttribute("href")).toContain("plan=qualified");
    expect(figure.getAttribute("href")).toContain("plan_period=week");
    expect(figure.getAttribute("href")).toContain("plan_on=2026-11-09");
    expect(screen.getByText("2 to go")).toBeInTheDocument();
    expect(screen.getByText("3 days left")).toBeInTheDocument();
  });

  it("says when the target is met and the week is over, and leaves a zero count as plain text", () => {
    wrap(
      <WeekStrip
        line={line({ count: 4, remaining: 0, met: true, days_left: 0 })}
      />,
    );
    expect(screen.getByText("Target met")).toBeInTheDocument();
    expect(screen.getByText("week over")).toBeInTheDocument();
    wrap(
      <WeekStrip
        line={line({
          count: 0,
          person: { id: "u2", name: "Sam" },
          plan_role: "sdr",
          target: 3,
          remaining: 3,
          list_kind: "counted",
        })}
      />,
    );
    expect(screen.queryByRole("link", { name: "0 of 3" })).toBeNull();
  });

  it("groups the team by pod with the AEs' total, listing SDRs on their own line", () => {
    const team: WeeklyTeam = {
      week_label: "Week of 9 Nov",
      week_start: "2026-11-09",
      week_end: "2026-11-15",
      count: 2,
      target: 4,
      pods: [
        {
          key: "us",
          label: "US pod",
          count: 2,
          target: 4,
          lines: [
            line(),
            line({
              person: { id: "u2", name: "Sam" },
              plan_role: "sdr",
              count: 1,
              target: 3,
              remaining: 2,
              list_kind: "counted",
            }),
          ],
        },
      ],
    };
    wrap(<TeamWeek team={team} />);
    expect(screen.getByText("2 of 4 across the AEs")).toBeInTheDocument();
    expect(screen.getByText("2 of 4 (AEs)")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "1 of 3" }).getAttribute("href"),
    ).toContain("plan=counted");
  });
});
