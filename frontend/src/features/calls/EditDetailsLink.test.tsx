import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { EditDetailsLink } from "./EditDetailsLink";

describe("EditDetailsLink", () => {
  it("opens the prospect's page in a new tab, so the call stays open", () => {
    render(<EditDetailsLink prospectId="p-1" />);
    const link = screen.getByRole("link", { name: /Edit details/ });
    expect(link).toHaveAttribute("href", "/prospects/p-1");
    expect(link).toHaveAttribute("target", "_blank");
  });
});
