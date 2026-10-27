import { render, screen } from "@testing-library/react";
import { MemoryRouter, Link } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { Button } from "./button";

describe("Button", () => {
  it("renders as the link it wraps with asChild", () => {
    render(
      <MemoryRouter>
        <Button asChild variant="primary">
          <Link to="/accounts/find">Find companies</Link>
        </Button>
      </MemoryRouter>,
    );

    const link = screen.getByRole("link", { name: "Find companies" });
    expect(link).toHaveAttribute("href", "/accounts/find");
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("shows a spinner and blocks clicks while loading", () => {
    render(<Button loading>Save</Button>);

    const button = screen.getByRole("button", { name: "Save" });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("aria-busy", "true");
  });
});
