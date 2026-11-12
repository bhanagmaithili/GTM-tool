import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { MeasureList } from "./MeasureList";

describe("a measure's hover text", () => {
  it("is the one place a figure says what it counts, and a figure without one stays plain", () => {
    render(
      <TooltipProvider>
        <MemoryRouter>
          <MeasureList
            line={80}
            measures={[
              { key: "touches", label: "Touches (email, calls, LinkedIn)", value: 10, target: 100, percent: 10, unit: "count", tracked: true, help: "Emails, calls and LinkedIn touches." },
              { key: "other", label: "Other", value: 1, target: 2, percent: 50, unit: "count", tracked: true, help: "" },
            ]}
          />
        </MemoryRouter>
      </TooltipProvider>,
    );
    expect(screen.getByText("Touches (email, calls, LinkedIn)")).toHaveClass("cursor-help");
    expect(screen.getByText("Other")).not.toHaveClass("cursor-help");
  });
});
