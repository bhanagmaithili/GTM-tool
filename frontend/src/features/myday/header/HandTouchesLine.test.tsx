import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { HandTouchesLine } from "./HandTouchesLine";

const show = (count: number) => render(<MemoryRouter><HandTouchesLine count={count} /></MemoryRouter>);

describe("The hand touches line on My Day", () => {
  it("says how many touches are waiting on Review & send, linking there", () => {
    show(3);
    expect(screen.getByTestId("hand-touches-line").textContent).toBe("3 touches waiting on Review & send");
    expect(screen.getByRole("link", { name: "Review & send" }).getAttribute("href")).toBe("/review-send");
  });

  it("says touch for one, and nothing for none", () => {
    const { unmount } = show(1);
    expect(screen.getByTestId("hand-touches-line").textContent).toBe("1 touch waiting on Review & send");
    unmount();
    expect(show(0).container.textContent).toBe("");
  });
});
