import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { JourneyStep } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { FunnelRows } from "./FunnelRows";

const steps: JourneyStep[] = [
  { key: "reached", label: "Reached", group: "Outreach", count: 656, trust: "solid", trust_note: "n" },
  { key: "responded", label: "Responded", group: "Outreach", count: 61, trust: "partial", trust_note: "n" },
];
const scope = { windowDays: 30, from: "", to: "" };
const show = (props: Partial<Parameters<typeof FunnelRows>[0]>) =>
  render(<MemoryRouter><TooltipProvider><FunnelRows steps={steps} {...props} /></TooltipProvider></MemoryRouter>);

describe("FunnelRows", () => {
  it("says the unit next to each team step number and links it to its accounts", () => {
    show({ scope });
    expect(screen.getByRole("link", { name: /Responded: 61 accounts/ }).getAttribute("href")).toContain("drill=team_responded");
    expect(screen.getAllByText("accounts").length).toBe(2);
  });

  it("shows plain numbers with no unit and no link when it is one person's or filtered (no team lists)", () => {
    show({});
    expect(screen.queryByText("accounts")).toBeNull();
    expect(screen.queryByRole("link", { name: /Responded: 61/ })).toBeNull();
  });
});
