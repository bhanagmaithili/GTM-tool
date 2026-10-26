import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import SafeLink from "./SafeLink";
import { ContactActionButton } from "../pages/accountSourcingContactDetailShared";

describe("SafeLink", () => {
  it("renders a stored javascript: URL as plain text", () => {
    render(<SafeLink href="javascript:alert(document.domain)" className="chip">LinkedIn</SafeLink>);
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(screen.getByText("LinkedIn")).toHaveClass("chip");
  });

  it("opens web links in a new tab", () => {
    render(<SafeLink href="linkedin.com/in/jane">LinkedIn</SafeLink>);
    const link = screen.getByRole("link", { name: "LinkedIn" });
    expect(link).toHaveAttribute("href", "https://linkedin.com/in/jane");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("keeps mail links in the same tab", () => {
    render(<SafeLink href="mailto:jane@acme.com">Email</SafeLink>);
    const link = screen.getByRole("link", { name: "Email" });
    expect(link).not.toHaveAttribute("target");
    expect(link).not.toHaveAttribute("rel");
  });
});

describe("ContactActionButton", () => {
  it("does not render a javascript: LinkedIn URL as a link", () => {
    render(<ContactActionButton icon={null} label="LinkedIn" href="javascript:alert(1)" />);
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.getByText("LinkedIn")).toBeInTheDocument();
  });

  it("opens a LinkedIn profile in a new tab", () => {
    render(<ContactActionButton icon={null} label="LinkedIn" href="https://www.linkedin.com/in/jane" />);
    const link = screen.getByRole("link", { name: "LinkedIn" });
    expect(link).toHaveAttribute("href", "https://www.linkedin.com/in/jane");
    expect(link).toHaveAttribute("target", "_blank");
  });
});
