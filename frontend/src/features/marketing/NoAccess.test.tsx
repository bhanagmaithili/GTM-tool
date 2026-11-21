import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { ApiError } from "@/shared/api/http";
import { isForbidden, LoadFailed, NoAccess } from "./NoAccess";

const show = (ui: React.ReactNode) => render(<MemoryRouter>{ui}</MemoryRouter>);

describe("NoAccess", () => {
  it("says the person has no access and offers a Back link to Marketing", () => {
    show(<NoAccess />);
    expect(screen.getByText("You do not have access to this page")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Back/ })).toHaveAttribute("href", "/marketing");
  });

  it("takes a 403 for no access and anything else for a plain load failure", () => {
    expect(isForbidden(new ApiError(403, "Forbidden"))).toBe(true);
    expect(isForbidden(new ApiError(500, "Oops"))).toBe(false);
    expect(isForbidden(new Error("network"))).toBe(false);
    show(<LoadFailed error={new ApiError(403, "Forbidden")} title="Plan didn't load" />);
    expect(screen.getByText("You do not have access to this page")).toBeInTheDocument();
    expect(screen.queryByText("Plan didn't load")).toBeNull();
  });

  it("keeps the page's own line for a real failure", () => {
    show(<LoadFailed error={new ApiError(500, "Oops")} title="Plan didn't load" />);
    expect(screen.getByText("Plan didn't load")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Back/ })).toBeNull();
  });
});
