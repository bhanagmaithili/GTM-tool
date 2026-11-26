import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { SlotItem } from "./planApi";
import { MissingList, RiskTag } from "./PlanParts";

vi.mock("./planApi", () => ({ useAddSlot: () => ({}), useStepDone: () => ({}) }));

const slot = (more: Partial<SlotItem> = {}) => ({ run_id: "r1", slot_state: "to_plan", publish_on: "2000-01-01", missing: ["A topic", "A reader"], ...more }) as SlotItem;

describe("Plan slot risk and missing fields", () => {
  it("tags a past-due slot Overdue with the reason", () => {
    render(<RiskTag item={slot()} />);
    expect(screen.getByText("Overdue")).toBeTruthy();
    expect(screen.getByText(/still missing topic, reader/)).toBeTruthy();
  });
  it("shows nothing for a done slot", () => {
    const { container } = render(<RiskTag item={slot({ slot_state: "triggered", lane: "done" })} />);
    expect(container.textContent).toBe("");
  });
  it("names what is still to fill in", () => {
    render(<MissingList item={slot()} />);
    expect(screen.getByText("2 to fill in")).toBeTruthy();
    expect(screen.getByText("Missing: topic, reader")).toBeTruthy();
  });
});
