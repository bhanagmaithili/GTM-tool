import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { GoalPercent, goalSub, goalTone } from "./GoalPercent";

describe("Goal %", () => {
  it("is red under 50, orange from 50 to 75, green above 75", () => {
    expect([0, 49.9, 50, 75, 75.1, 100].map(goalTone)).toEqual(["danger", "danger", "warning", "warning", "success", "success"]);
  });
  it("always shows the percentage as text, and a dash when there is no goal", () => {
    const { rerender } = render(<GoalPercent percent={62.4} />);
    expect(screen.getByText("62%")).toBeInTheDocument();
    rerender(<GoalPercent percent={null} />);
    expect(screen.getByText("—")).toBeInTheDocument();
    expect(goalSub(3, 4)).toBe("3 of 4");
    expect(goalSub(1, 12.5)).toBe("1 of 12.5");
  });
});
