import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { PrepTag } from "./MeetingBits";
import { dayLabel, groupByDay, timeOf, zoneName } from "./meetingTime";
import { MeetingZonePicker } from "./MeetingZonePicker";

// 2026-11-13 02:30 UTC: still the 12th in Los Angeles, already the 13th in London and the 13th (08:00) in Kolkata.
const AT = "2026-11-13T02:30:00Z";
const NOW = new Date("2026-11-12T20:00:00Z");

describe("the meetings page's time zone", () => {
  it("reads a time, its short name and its day in the zone chosen", () => {
    expect(timeOf(AT, "America/Los_Angeles")).toMatch(/6:30\s?PM/);
    expect(zoneName(AT, "America/Los_Angeles")).toBe("PST");
    expect(timeOf(AT, "Asia/Kolkata")).toMatch(/8:00\s?AM/);
    expect(dayLabel(AT, NOW, "America/Los_Angeles")).toBe("Today");
    // 09:00 UTC on the 13th is 01:00 tomorrow in Los Angeles and 22:00 today in Auckland, where it is already the 13th.
    expect(dayLabel("2026-11-13T09:00:00Z", NOW, "America/Los_Angeles")).toBe("Tomorrow");
    expect(dayLabel("2026-11-13T09:00:00Z", NOW, "Pacific/Auckland")).toBe("Today");
  });

  it("breaks the day headings where the zone's midnight is", () => {
    const items = [{ scheduled_at: "2026-11-13T05:00:00Z" }, { scheduled_at: "2026-11-13T09:00:00Z" }];
    expect(groupByDay(items, NOW, "America/Los_Angeles")).toHaveLength(2); // 21:00 on the 12th and 01:00 on the 13th
    expect(groupByDay(items, NOW, "UTC")).toHaveLength(1); // both on the 13th
    const late = [{ scheduled_at: "2026-11-13T07:30:00Z" }, { scheduled_at: "2026-11-13T08:30:00Z" }];
    expect(groupByDay(late, NOW, "America/Los_Angeles").map((g) => g.label)).toEqual(["Today", "Tomorrow"]); // 23:30 and 00:30
    expect(groupByDay(late, NOW, "UTC")).toHaveLength(1);
  });

  it("opens the picker with this device first and reports a choice or the return to the device", async () => {
    const onChange = vi.fn();
    render(<MeetingZonePicker zone="Europe/Berlin" chosen={null} browser="Europe/Berlin" onChange={onChange} />);
    const select = screen.getByRole("combobox", { name: "Time zone" });
    expect(screen.getAllByRole("option")[0]).toHaveTextContent(/This device: Europe\/Berlin/);
    await userEvent.selectOptions(select, "America/Los_Angeles");
    expect(onChange).toHaveBeenCalledWith("America/Los_Angeles");
  });
});

describe("the brief tag", () => {
  const prep = (over: object) => ({ prep: { agent_brief: true, researched: true, brief_due: true, ...over }, needs_review: false, internal: false, account: null, deal: null }) as never;
  const wrap = (node: React.ReactNode) => render(<TooltipProvider><MemoryRouter>{node}</MemoryRouter></TooltipProvider>);

  it("opens the brief when there is one, reachable by keyboard", async () => {
    wrap(<PrepTag meeting={prep({})} id="m1" from="?view=upcoming" />);
    const link = screen.getByRole("link", { name: "Open the brief" });
    expect(link).toHaveAttribute("href", "/meetings/m1?tab=prep");
    await userEvent.tab();
    expect(link).toHaveFocus();
  });

  it("stays plain, or says no brief yet, when there is nothing to open", () => {
    wrap(<PrepTag meeting={prep({ agent_brief: false, researched: false })} id="m1" />);
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(screen.getByText("No brief yet")).toBeInTheDocument();
  });
});
