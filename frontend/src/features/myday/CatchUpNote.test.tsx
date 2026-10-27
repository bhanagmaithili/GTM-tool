import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { CatchUpNote } from "./DayPanels";

function show(personId?: string) {
  render(
    <MemoryRouter>
      <CatchUpNote catchUp={{ tasks: 3, followups: 1, oldest: "2026-06-08T09:00:00Z" }} personId={personId} />
    </MemoryRouter>,
  );
}

describe("CatchUpNote", () => {
  it("counts what's been overdue for over a week and links to your overdue tasks and follow-ups", () => {
    show();
    expect(screen.getByText(/3 tasks and 1 follow-up have been overdue for more than a week/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Review tasks" })).toHaveAttribute("href", "/tasks?due=overdue");
    expect(screen.getByRole("link", { name: "Review follow-ups" })).toHaveAttribute("href", "/prospects?mine=1&followup=overdue");
  });

  it("opens a teammate's overdue tasks on the team view", () => {
    show("u2");
    expect(screen.getByRole("link", { name: "Review tasks" })).toHaveAttribute("href", "/tasks?scope=team&assignee=u2&due=overdue");
    expect(screen.queryByRole("link", { name: "Review follow-ups" })).not.toBeInTheDocument();
  });
});
