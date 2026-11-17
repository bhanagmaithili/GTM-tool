import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { PlayHandoff, type HandoffFields } from "./PlayHandoff";

const show = (play: HandoffFields) =>
  render(
    <MemoryRouter>
      <PlayHandoff play={play} />
    </MemoryRouter>,
  );

describe("PlayHandoff", () => {
  it("shows who got the deal, when, and links to the deal and to Review & send once accepted", () => {
    show({ deal_id: "d1", draft_id: "x1", handed_to: { id: "u1", name: "Ada Owner" }, handed_on: "2026-11-17T09:00:00" });
    expect(screen.getByText(/Handed to Ada Owner/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the expansion deal" })).toHaveAttribute("href", "/deals/d1");
    expect(screen.getByRole("link", { name: /Open Review & send/ })).toHaveAttribute("href", "/review-send");
  });

  it("shows nothing when the play has not made a deal (proposed or declined)", () => {
    const { container } = show({ deal_id: null, draft_id: null, handed_to: null, handed_on: null });
    expect(container).toBeEmptyDOMElement();
  });
});
