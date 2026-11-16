import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ReadinessPanel, readinessCount } from "./ReadinessPanel";

const gap = { key: "no_meetings", label: "No meetings are booked with the accounts attending", detail: "Nothing is tagged to this event yet." };

describe("ReadinessPanel", () => {
  it("lists what is missing with its detail and counts the gaps", () => {
    const view = { day: "2026-11-20", days_to_go: 11, ready: false, gaps: [gap] };
    render(<ReadinessPanel readiness={view} />);
    expect(screen.getByText(gap.label)).toBeInTheDocument();
    expect(screen.getByText(gap.detail)).toBeInTheDocument();
    expect(screen.getByText(/11 days to go/)).toBeInTheDocument();
    expect(readinessCount(view)).toBe("1 gap");
  });

  it("says so when nothing is missing", () => {
    const view = { day: "2026-11-20", days_to_go: 3, ready: true, gaps: [] };
    render(<ReadinessPanel readiness={view} />);
    expect(screen.getByText("Nothing is missing today.")).toBeInTheDocument();
    expect(readinessCount(view)).toBe("Ready");
  });
});
