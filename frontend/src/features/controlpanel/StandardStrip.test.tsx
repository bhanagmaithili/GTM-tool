import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { PlanStandard } from "@/shared/api/generated/model";
import { StandardStrip } from "./StandardStrip";

const POINTS: PlanStandard["points"] = [
  { key: "start", label: "Explicit start and channel", state: "yes", why: "A content sequence is set for this channel." },
  { key: "inputs", label: "Central inputs", state: "yes", why: "Its pieces cite approved facts." },
  { key: "draft", label: "Agents draft and claims are checked", state: "no", why: "No sequence has a drafting step yet." },
  { key: "chain", label: "Named review chain", state: "yes", why: "Every step has a holder." },
  { key: "publish", label: "Published through the tool's API", state: "not_built", why: "No publish slot exists yet." },
  { key: "status", label: "Status comes back by itself", state: "not_built", why: "No tool connection exists yet." },
  { key: "measure", label: "Measured by API sync", state: "no", why: "No metric value for this channel." },
];
const standard: PlanStandard = { ticks: 3, points: POINTS };

describe("the Standard strip", () => {
  it("shows how many of the 7 points are met", () => {
    render(<StandardStrip standard={standard} />);
    expect(screen.getByText("3 of 7")).toBeTruthy();
    expect(screen.queryByLabelText("The 7 points")).toBeNull();
  });

  it("says Not built for a point the CRM cannot do yet, in the mark's label", () => {
    render(<StandardStrip standard={standard} />);
    expect(screen.getByTitle("Published through the tool's API: Not built. No publish slot exists yet.")).toBeTruthy();
    expect(screen.getByTitle("Agents draft and claims are checked: Not yet. No sequence has a drafting step yet.")).toBeTruthy();
  });

  it("opens the list of all 7 points with state and reason when tapped, and closes it again", () => {
    render(<StandardStrip standard={standard} />);
    fireEvent.click(screen.getByRole("button", { name: /3 of 7 points met/ }));
    const list = screen.getByLabelText("The 7 points");
    expect(list.querySelectorAll("li")).toHaveLength(7);
    expect(screen.getByText("No tool connection exists yet.")).toBeTruthy();
    expect(screen.getAllByText("Not built")).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: /Hide the points/ }));
    expect(screen.queryByLabelText("The 7 points")).toBeNull();
  });
});
