import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { InProgressElsewhere, SlotWho } from "./InProgress";
import type { ProgressItem, SlotItem } from "./planApi";

const piece = (more: Partial<ProgressItem> = {}): ProgressItem => ({ piece_id: "p1", title: "Founder post on go-lives", channel: "LinkedIn founder and leader posts", kind: "post", status: "in_review", stage: "In review", started_by: "Rakesh", owner: "Vinay", next_action: "waiting on Vinay: approval", updated_at: "2026-11-25T10:00:00", ...more });

describe("In progress elsewhere", () => {
  it("lists each open piece with who started it, the owner, the stage and the next action", () => {
    render(<MemoryRouter><InProgressElsewhere items={[piece()]} /></MemoryRouter>);
    expect(screen.getByRole("link", { name: "Founder post on go-lives" }).getAttribute("href")).toBe("/marketing/pieces/p1");
    for (const text of ["LinkedIn founder and leader posts", "Rakesh", "Vinay", "In review", "waiting on Vinay: approval"]) expect(screen.getAllByText(text).length).toBeGreaterThan(0);
  });
  it("says so when nothing is in progress elsewhere, and names a piece with no recorded person", () => {
    const none = render(<MemoryRouter><InProgressElsewhere items={[]} /></MemoryRouter>);
    expect(screen.getByText("Nothing else is in progress.")).toBeTruthy();
    none.unmount();
    render(<MemoryRouter><InProgressElsewhere items={[piece({ started_by: null, owner: null, channel: null })]} /></MemoryRouter>);
    expect(screen.getByText("Not recorded")).toBeTruthy();
    expect(screen.getByText("No one")).toBeTruthy();
    expect(screen.getByText("No channel")).toBeTruthy();
  });
});

describe("SlotWho", () => {
  it("shows who started the slot's piece, who has it and the next step; nothing without a piece", () => {
    const item = { piece_id: "p1", started_by: "the sequence Blog articles", piece_owner: "Harika", next_action: "send it for review" } as SlotItem;
    const shown = render(<SlotWho item={item} />);
    expect(screen.getByText("Started by the sequence Blog articles")).toBeTruthy();
    expect(screen.getByText("With Harika")).toBeTruthy();
    expect(screen.getByText("Next: send it for review")).toBeTruthy();
    shown.unmount();
    const empty = render(<SlotWho item={{ ...item, piece_id: null } as unknown as SlotItem} />);
    expect(empty.container.textContent).toBe("");
  });
});
