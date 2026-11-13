import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { PersonLink } from "./PersonLink";
import { publicLinkedIn } from "./publicLinkedIn";

function show(linkedinUrl?: string | null) {
  const onRow = vi.fn();
  render(
    <MemoryRouter>
      <div onClick={onRow}>
        <PersonLink id="c1" name="Dana Reyes" linkedinUrl={linkedinUrl} />
      </div>
    </MemoryRouter>,
  );
  return onRow;
}

describe("PersonLink", () => {
  it("opens the person's page in a new tab without toggling the row", () => {
    const onRow = show();
    const link = screen.getByRole("link", { name: "Dana Reyes" });
    expect(link).toHaveAttribute("href", "/prospects/c1");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    fireEvent.click(link);
    expect(onRow).not.toHaveBeenCalled();
    expect(screen.queryByLabelText(/LinkedIn/)).toBeNull();
  });

  it("links a public /in/ address in a new tab, and clicking it does not toggle the row", () => {
    const onRow = show("https://www.linkedin.com/in/dana-reyes");
    const icon = screen.getByRole("link", { name: "LinkedIn profile of Dana Reyes" });
    expect(icon).toHaveAttribute("href", "https://www.linkedin.com/in/dana-reyes");
    expect(icon).toHaveAttribute("target", "_blank");
    expect(icon).toHaveAttribute("rel", "noopener noreferrer");
    fireEvent.click(icon);
    expect(onRow).not.toHaveBeenCalled();
  });

  it.each([[null], ["https://www.linkedin.com/sales/lead/ACwAAB123,NAME_SEARCH"], ["https://www.linkedin.com/in/ACoAAB1234567890abc"], ["https://evil.example/in/dana"], ["http://www.linkedin.com/in/dana"]])("shows a disabled icon for %s", (url) => {
    const onRow = show(url);
    expect(screen.queryByRole("link", { name: /LinkedIn profile/ })).toBeNull();
    const icon = screen.getByLabelText("No LinkedIn address for Dana Reyes");
    expect(icon).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(icon);
    expect(onRow).not.toHaveBeenCalled();
  });

  it("publicLinkedIn accepts only https public /in/ slugs", () => {
    expect(publicLinkedIn("linkedin.com/in/dana")).toBe("https://linkedin.com/in/dana");
    expect(publicLinkedIn("https://www.linkedin.com/company/x")).toBeNull();
    expect(publicLinkedIn(undefined)).toBeNull();
  });
});
