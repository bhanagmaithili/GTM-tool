import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { MyDayRow, openTarget } from "./MyDayRow";
import type { MyDayItem } from "./types";

const item = (over: Partial<MyDayItem> = {}): MyDayItem => ({
  key: "task:t1", source_kind: "backlog_todo", source_id: "review:c1", title: "Review 3 new ideas · Pillar pages (5)", owner_id: "u1", owner_name: "Harika", due_on: null, group: "today", tag: "planning",
  tag_label: "Planning", event_name: null, status: "open", open_as: "task", open_id: "t1", task_id: "t1", ...over,
});

describe("My day deep links", () => {
  it("a planning item opens the channel's Backlog on the tab it names, not the task sheet", () => {
    const link = "/marketing/backlog?channel=c1&tab=to_review";
    expect(openTarget(item({ link }))).toBe(link);
    render(<MemoryRouter><MyDayRow item={item({ link })} /></MemoryRouter>);
    expect(screen.getByRole("link")).toHaveAttribute("href", link);
    expect(screen.getByText("Planning")).toBeInTheDocument();
  });
  it("a draft opens the backend's link, else the piece page (never the old Review & send)", () => {
    expect(openTarget(item({ tag: "review", open_as: "piece", open_id: "p1", link: "/marketing/publish?piece=p1" }))).toBe("/marketing/publish?piece=p1"); // the action rule lives in the backend link
    expect(openTarget(item({ tag: "review", open_as: "piece", open_id: "p1" }))).toBe("/marketing/pieces/p1");
  });
  it("an item with no link, or a link that leaves the app, opens as before", () => {
    expect(openTarget(item({ link: null }))).toBe("/marketing/my-day?tab=my_day&task=t1");
    expect(openTarget(item({ link: "https://elsewhere.example/x" }))).toBe("/marketing/my-day?tab=my_day&task=t1");
  });
});
