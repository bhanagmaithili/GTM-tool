import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { Meeting } from "@/shared/api/generated/model";
import { MeetingsToday } from "./DayPanels";

const NOW = new Date("2026-11-02T09:00:00");
const meeting = (over: Partial<Meeting>): Meeting => ({
  id: "m1",
  title: "Discovery",
  at: "2026-11-02T15:00:00",
  status: "scheduled",
  meeting_type: null,
  call_level: null,
  account: null,
  deal: null,
  url: null,
  has_brief: false,
  ...over,
});

function brief(item: Meeting) {
  render(
    <MemoryRouter>
      <MeetingsToday meetings={[item]} now={NOW} />
    </MemoryRouter>,
  );
}

describe("Today's meetings", () => {
  it("opens the Deal Assistant's brief on the deal", () => {
    brief(meeting({ has_brief: true, deal: { id: "d1", name: "Acme - Beacon" } }));
    expect(screen.getByRole("link", { name: /Read the brief/ }).getAttribute("href")).toBe("/deals/d1?tab=cycle");
  });

  it("offers prep on the meeting page while there's no brief", () => {
    brief(meeting({ deal: { id: "d1", name: "Acme - Beacon" } }));
    expect(screen.getByRole("link", { name: /Prep/ }).getAttribute("href")).toBe("/meetings/m1");
  });

  it("asks for the outcome of one that's over", () => {
    brief(meeting({ at: "2026-11-02T08:00:00", has_brief: true, deal: { id: "d1", name: "Acme - Beacon" } }));
    expect(screen.getByRole("link", { name: /Log the outcome/ }).getAttribute("href")).toBe("/meetings/m1?tab=outcome");
  });
});
