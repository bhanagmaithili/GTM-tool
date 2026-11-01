import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Meeting, Suggestion } from "@/shared/api/generated/model";
import { notifications } from "@/shared/api/legacy";
import { toast } from "@/shared/ui";
import { MeetingsToday, Suggestions } from "./DayPanels";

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
  it("opens the Deal Assistant's brief on the meeting's own page", () => {
    brief(meeting({ has_brief: true, deal: { id: "d1", name: "Acme - Beacon" } }));
    expect(screen.getByRole("link", { name: /Read the brief/ }).getAttribute("href")).toBe("/meetings/m1");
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

describe("Waiting for your decision", () => {
  const suggestion = (over: Partial<Suggestion>): Suggestion => ({ notification_id: "n1", type: "meeting_booked_suggest_deal", title: "Meeting booked with Dana Lee", body: null, prospect_id: "p1", at: "2026-11-02T08:00:00", has_open_deal: false, ...over });

  function decide(item: Suggestion) {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <Routes>
            <Route path="/" element={<Suggestions items={[item]} now={NOW} />} />
            <Route path="/deals/:id" element={<p>The deal page</p>} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  }

  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(notifications, "accept").mockResolvedValue({ deal_id: "d1" } as Awaited<ReturnType<typeof notifications.accept>>);
    vi.spyOn(toast, "success").mockImplementation(() => "toast");
  });

  it("creates a deal when they have none", async () => {
    decide(suggestion({}));
    fireEvent.click(screen.getByRole("button", { name: "Create the deal" }));
    await waitFor(() => expect(screen.getByText("The deal page")).toBeTruthy());
    expect(toast.success).toHaveBeenCalledWith("Deal created");
  });

  it("opens the deal they already have and doesn't claim to have made one", async () => {
    decide(suggestion({ has_open_deal: true }));
    fireEvent.click(screen.getByRole("button", { name: "Open the deal" }));
    await waitFor(() => expect(screen.getByText("The deal page")).toBeTruthy());
    expect(toast.success).not.toHaveBeenCalled();
  });
});
