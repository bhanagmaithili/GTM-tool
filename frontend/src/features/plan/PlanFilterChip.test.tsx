import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { PlanFilterChip } from "./PlanFilterChip";
import { MEETING_LISTS } from "./planFilter";

const filter = { plan: "waiting_all", user: "", period: "month" as const, on: "" };
const chip = (props: object) => render(<PlanFilterChip filter={filter} labels={MEETING_LISTS} onClear={() => {}} total={8} {...props} />);

describe("the bar on a page a Quota link opened", () => {
  it("says how many of the figure are shown and how many are private, instead of a silent shortfall", () => {
    chip({ of: 10, hidden: 2 });
    expect(screen.getByText(/8 of 10 shown, 2 private/)).toBeInTheDocument();
  });

  it("reads as a plain count when nothing is missing, with points for an SDR's list", () => {
    chip({ of: 8, hidden: 0, points: 9 });
    expect(screen.getByText(/· 8 meetings, 9 points/)).toBeInTheDocument();
    expect(screen.queryByText(/shown/)).not.toBeInTheDocument();
  });
});
