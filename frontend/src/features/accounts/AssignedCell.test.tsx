import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ASSIGNED_OPTIONS } from "./assigned";
import { AssignedCell } from "./AssignedCell";

describe("the Assigned column", () => {
  it("shows the date and how long ago", () => {
    const at = new Date(Date.now() - 3 * 24 * 3600 * 1000).toISOString();
    render(<AssignedCell at={at} owned />);
    expect(screen.getByText("3 days ago")).toBeTruthy();
  });

  it("says Before tracking for an owned row with no date, and shows a dash when nobody owns it", () => {
    const { rerender } = render(<AssignedCell at={null} owned />);
    expect(screen.getByText("Before tracking")).toBeTruthy();
    rerender(<AssignedCell at={null} owned={false} />);
    expect(screen.getByText("—")).toBeTruthy();
  });

  it("offers any time, then 7, 30 and 90 days", () => {
    expect(ASSIGNED_OPTIONS.map((option) => option.value)).toEqual(["", "7", "30", "90"]);
  });
});
