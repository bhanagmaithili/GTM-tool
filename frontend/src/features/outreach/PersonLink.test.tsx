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

  it("shows a disabled icon only when there is no address at all", () => {
    const onRow = show(null);
    expect(screen.queryByRole("link", { name: /LinkedIn/ })).toBeNull();
    const icon = screen.getByLabelText("No LinkedIn address for Dana Reyes");
    expect(icon).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(icon);
    expect(onRow).not.toHaveBeenCalled();
  });

  it.each([["https://www.linkedin.com/sales/lead/ACwAAB123,NAME_SEARCH"], ["https://www.linkedin.com/in/ACoAAB1234567890abc"]])("says a stored non-public address is a link, and opens it: %s", (url) => {
    const onRow = show(url);
    expect(screen.queryByLabelText(/No LinkedIn address/)).toBeNull();
    const icon = screen.getByRole("link", { name: "LinkedIn link for Dana Reyes (not a public profile)" });
    expect(icon).toHaveAttribute("href", url);
    expect(icon).toHaveAttribute("target", "_blank");
    fireEvent.click(icon);
    expect(onRow).not.toHaveBeenCalled();
  });

  it("says a saved address that is not a linkedin.com link does not open", () => {
    show("https://evil.example/in/dana");
    expect(screen.queryByRole("link", { name: /LinkedIn/ })).toBeNull();
    expect(screen.getByLabelText("No LinkedIn address for Dana Reyes")).toHaveAttribute("aria-disabled", "true");
  });

  it("shows a live link for the http:// form Watchtower stores", () => {
    show("http://www.linkedin.com/in/megrhem");
    expect(screen.getByRole("link", { name: /LinkedIn profile/ })).toHaveAttribute("href", "https://www.linkedin.com/in/megrhem");
  });

  it("publicLinkedIn accepts public /in/ slugs over http or https and returns https", () => {
    expect(publicLinkedIn("http://www.linkedin.com/in/megrhem")).toBe("https://www.linkedin.com/in/megrhem");
    expect(publicLinkedIn("linkedin.com/in/dana")).toBe("https://linkedin.com/in/dana");
    expect(publicLinkedIn("https://www.linkedin.com/company/x")).toBeNull();
    expect(publicLinkedIn(undefined)).toBeNull();
  });
});

describe("PersonLink in Partnerships", () => {
  it("opens the Partnerships person page from a Partnerships page, and Sales stays as it is", () => {
    window.history.pushState({}, "", "/partners/review-send");
    const { unmount } = render(<MemoryRouter><PersonLink id="c1" name="Dana Reyes" /></MemoryRouter>);
    expect(screen.getByRole("link", { name: "Dana Reyes" })).toHaveAttribute("href", "/partners/prospects/c1");
    unmount();
    window.history.pushState({}, "", "/review-send");
    render(<MemoryRouter><PersonLink id="c1" name="Dana Reyes" /></MemoryRouter>);
    expect(screen.getByRole("link", { name: "Dana Reyes" })).toHaveAttribute("href", "/prospects/c1");
    window.history.pushState({}, "", "/");
  });
});
