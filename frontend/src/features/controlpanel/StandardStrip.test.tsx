import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { PlanGates, PlanStandard } from "@/shared/api/generated/model";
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
const gates: PlanGates = {
  met: 2,
  gates: [
    { key: "G0", label: "Set up", state: "yes", why: "Owner, approver and rhythm are set." },
    { key: "G1", label: "Sense sources syncing", state: "not_built", why: "No tool connection reports a last-synced time yet." },
    { key: "G2", label: "Suggestion with evidence", state: "not_built", why: "The suggestion backlog does not exist yet." },
    { key: "G3", label: "Plan", state: "not_built", why: "The backlog does not exist yet." },
    { key: "G4", label: "Prepare from central facts", state: "no", why: "No piece cites approved facts." },
    { key: "G5", label: "Approve", state: "yes", why: "The chain has a person for every step." },
    { key: "G6", label: "Execute in a safe state", state: "not_built", why: "No publish slot exists yet." },
    { key: "G7", label: "Confirm", state: "not_built", why: "No status check exists yet." },
    { key: "G8", label: "Measure", state: "no", why: "No number from the last 30 days." },
    { key: "G9", label: "Learn", state: "not_built", why: "The intelligence agent does not read results yet." },
    { key: "G10", label: "Assured", state: "no", why: "No audit has run in the last 8 days." },
  ],
};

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

  it("shows the build gates behind the strip when they are given, and nothing extra when they are not", () => {
    const { rerender } = render(<StandardStrip standard={standard} gates={gates} />);
    fireEvent.click(screen.getByRole("button", { name: /3 of 7 points met/ }));
    expect(screen.getByText("Build gates (G0 to G10)")).toBeTruthy();
    expect(screen.getByText("2 of 11 met")).toBeTruthy();
    expect(screen.getByLabelText("The 11 build gates").querySelectorAll("li")).toHaveLength(11);
    expect(screen.getByText("The suggestion backlog does not exist yet.")).toBeTruthy();
    rerender(<StandardStrip standard={standard} />);
    expect(screen.queryByText("Build gates (G0 to G10)")).toBeNull();
    expect(screen.queryByLabelText("The 11 build gates")).toBeNull();
  });
});


describe("the Checker count on the strip", () => {
  const base = { points: [], ticks: 3 };
  it("shows pieces with open Checker flags, and nothing when there are none or the CRM does not store verdicts", () => {
    const { rerender } = render(<StandardStrip standard={{ ...base, checked: 4, open_flags: 2 }} />);
    expect(screen.getByText("2 pieces with open Checker flags")).toBeTruthy();
    rerender(<StandardStrip standard={{ ...base, checked: 4, open_flags: 1 }} />);
    expect(screen.getByText("1 piece with open Checker flags")).toBeTruthy();
    rerender(<StandardStrip standard={{ ...base, checked: 4, open_flags: 0 }} />);
    expect(screen.queryByText(/open Checker flags/)).toBeNull();
    rerender(<StandardStrip standard={{ ...base, checked: null, open_flags: null }} />);
    expect(screen.queryByText(/open Checker flags/)).toBeNull();
  });
});
