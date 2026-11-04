import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { WaitingHeldList } from "./WaitingHeldList";

describe("Waiting campaigns that won't start", () => {
  it("names each person and why, linking to them to end it", () => {
    render(
      <MemoryRouter>
        <WaitingHeldList held={[{ contact_id: "c3", name: "Three Lee", account: "Parked Co", note: "Parked Co is marked Not a fit." }]} />
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "Three Lee" }).getAttribute("href")).toBe("/prospects/c3");
    expect(screen.getByText(/Parked Co is marked Not a fit\./)).toBeTruthy();
  });

  it("shows nothing when none are held", () => {
    const { container } = render(<WaitingHeldList held={[]} />);
    expect(container.textContent).toBe("");
  });
});
