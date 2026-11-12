import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { WaitingHeldList, WaitingSummaryLine } from "./WaitingHeldList";

describe("Waiting campaigns that won't start", () => {
  it("names each person and why, linking to them to end it", () => {
    render(
      <MemoryRouter>
        <WaitingHeldList held={[{ contact_id: "c3", name: "Three Lee", account: "Parked Co", note: "Parked Co is marked Not a fit." }]} />
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Three Lee" }).getAttribute("href")).toBe("/prospects/c3");
    expect(screen.getByText(/Parked Co is marked Not a fit\./)).toBeTruthy();
  });

  it("shows nothing when none are held", () => {
    const { container } = render(<WaitingHeldList held={[]} />);
    expect(container.textContent).toBe("");
  });
});

describe("What the room comes to", () => {
  it("says it once, with a link to the setting", () => {
    const note = "1,240 people waiting for room. Your inboxes send 70 a day; follow-ups due take 52 of that, so about 18 new people start a day. At this pace the last one starts in about 69 days.";
    const summary = { note, per_day: 70, follow_ups: 52, new_a_day: 18, days_to_clear: 69, link: "/settings/inboxes", link_label: "Change an inbox's cap or warm-up date" };
    render(
      <MemoryRouter>
        <WaitingSummaryLine summary={summary} waiting={1240} />
      </MemoryRouter>,
    );
    expect(screen.getByText(/about 18 new people start a day/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Change an inbox's cap or warm-up date" }).getAttribute("href")).toBe("/settings/inboxes");
  });

  it("shows the note as it comes, with the overdue follow-ups that stopped holding room", () => {
    const note = "12 people waiting for room. 3 overdue follow-ups no longer hold room. Your inboxes send 70 a day; follow-ups due take 52 of that, so about 18 new people start a day. At this pace the last one starts in about 1 day.";
    const summary = { note, per_day: 70, follow_ups: 52, new_a_day: 18, days_to_clear: 1, no_longer_holding: 3, link: "/settings/inboxes", link_label: "Change an inbox's cap or warm-up date" };
    render(
      <MemoryRouter>
        <WaitingSummaryLine summary={summary} waiting={12} />
      </MemoryRouter>,
    );
    expect(screen.getByText(/3 overdue follow-ups no longer hold room\. Your inboxes send 70 a day/)).toBeTruthy();
  });
});
