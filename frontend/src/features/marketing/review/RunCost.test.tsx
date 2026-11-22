import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { RunCost } from "./RunCost";

describe("RunCost", () => {
  it("shows nothing when no real agent worked on the piece", () => {
    const { container } = render(<RunCost lines={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("lists each call with its model calls and the dollars Studio reported, and totals only what was reported", () => {
    render(<RunCost lines={[{ stage: "Draft", agent: "social-drafter", calls: 3, cost_usd: 0.1234, at: "2026-11-22T04:00:00" }, { stage: "Check", agent: "checker-short-formats", calls: 1, cost_usd: null, at: "2026-11-22T04:05:00" }]} />);
    const box = screen.getByRole("region", { name: "Agent cost" });
    expect(box).toHaveTextContent("Agent cost: $0.1234");
    expect(box).toHaveTextContent("Draft (social-drafter): 3 calls, $0.1234");
    expect(box).toHaveTextContent("Check (checker-short-formats): 1 call, no cost reported");
  });
});
