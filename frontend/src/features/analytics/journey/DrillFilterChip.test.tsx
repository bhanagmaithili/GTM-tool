import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { DrillFilterChip } from "./DrillFilterChip";

const filter = { key: "reached", user: "", days: 7, from: "", to: "" };

describe("the bar on a page a My numbers link opened", () => {
  it("names the figure, its period and the count, and clears", async () => {
    const clear = vi.fn();
    render(<DrillFilterChip filter={filter} total={12} onClear={clear} />);
    expect(screen.getByText("From My numbers: Accounts reached · Last 7 days · 12 accounts")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /clear/i }));
    expect(clear).toHaveBeenCalled();
  });

  it("says people for a list of people", () => {
    render(<DrillFilterChip filter={{ ...filter, key: "people_reached" }} total={3} onClear={() => {}} />);
    expect(screen.getByText(/3 people/)).toBeInTheDocument();
  });
});
