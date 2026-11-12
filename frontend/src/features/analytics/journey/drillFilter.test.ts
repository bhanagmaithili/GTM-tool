import { describe, expect, it } from "vitest";

import { describeDrill, drillLink, drillQuery, readDrillFilter, writeDrillFilter } from "./drillFilter";

const week = { windowDays: 7, from: "", to: "" };

describe("links from My numbers to the lists behind them", () => {
  it("opens the page of the figure's own kind, for everyone, with the figure's period", () => {
    expect(drillLink("reached", week, 4)).toBe("/accounts?mine=0&drill=reached&drill_days=7");
    expect(drillLink("people_responded", { windowDays: 30, from: "", to: "" }, 2)).toBe("/prospects?mine=0&drill=people_responded&drill_days=30");
    expect(drillLink("demo_done", { windowDays: 7, from: "2026-11-01", to: "2026-11-09" }, 1)).toBe("/deals?mine=0&view=table&drill=demo_done&drill_from=2026-11-01&drill_to=2026-11-09");
  });

  it("leaves a zero, and a figure with no list, as plain text", () => {
    expect(drillLink("reached", week, 0)).toBeUndefined();
    expect(drillLink("sourced", week, 5)).toBeUndefined();
  });

  it("round-trips through the URL and the list query", () => {
    const filter = { key: "meeting", user: "u1", days: 7, from: "", to: "" };
    const params = writeDrillFilter(new URLSearchParams("q=x"), filter);
    expect(readDrillFilter(params)).toEqual(filter);
    expect(drillQuery(filter)).toEqual({ drill: "meeting", drill_user: "u1", drill_days: 7 });
    expect(writeDrillFilter(params, null).toString()).toBe("q=x");
    expect(readDrillFilter(new URLSearchParams("drill=nonsense"))).toBeNull();
    expect(describeDrill(filter)).toBe("Meetings booked · Last 7 days");
  });
});
