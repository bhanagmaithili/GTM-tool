import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { LocalTime } from "./ProspectCells";

const TUESDAY = new Date("2026-11-03T19:00:00Z");
const show = (timezone: string | null, source?: string | null) =>
  render(
    <TooltipProvider>
      <LocalTime timezone={timezone} source={source} now={TUESDAY} />
    </TooltipProvider>,
  );

describe("their local time (spec 53.6)", () => {
  it("says how sure it is", () => {
    show("America/New_York", "verified");
    expect(screen.getByText(/2:00 pm, US Eastern/)).toBeInTheDocument();
    expect(screen.getByText("· Verified")).toBeInTheDocument();
  });

  it("shows Time zone unknown, with no clock, for a default guess", () => {
    show("America/New_York", "fallback");
    expect(screen.getByText("Time zone unknown")).toBeInTheDocument();
    expect(screen.queryByText(/pm/)).toBeNull();
  });
});
