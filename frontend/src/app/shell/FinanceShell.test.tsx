import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import FinanceShell from "./FinanceShell";

const logout = vi.hoisted(() => vi.fn());
vi.mock("@/shared/session/auth", () => ({ useAuth: () => ({ user: { name: "Fiona Finance", role: "finance" }, logout }) }));
vi.mock("@/shared/session/theme", () => ({ useTheme: () => ["light", vi.fn()] }));
vi.mock("./AccountMenu", () => ({ AccountMenu: () => <div>Account menu</div> }));
vi.mock("./ViewAs", () => ({ ViewAsChip: () => <div>View as chip</div> }));
vi.mock("./BeaconWordmark", () => ({ BeaconWordmark: () => <div>beacon</div> }));

const open = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/" element={<FinanceShell />}>
          <Route path="approvals" element={<p>Approvals page</p>} />
          <Route path="approvals/:id" element={<p>One request</p>} />
          <Route path="events/spend" element={<p>Spend page</p>} />
          <Route path="*" element={<p>Some other page</p>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );

describe("the Finance frame", () => {
  it("shows Approvals and Event spend as the only menu items", () => {
    open("/approvals");
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(nav.querySelectorAll("a")).toHaveLength(2);
    expect(screen.getByRole("link", { name: "Event spend" })).toHaveAttribute("href", "/events/spend");
    expect(screen.getByRole("link", { name: "Approvals" })).toHaveAttribute("href", "/approvals");
    expect(screen.getByText("Approvals page")).toBeInTheDocument();
    expect(screen.queryByText("Settings")).toBeNull();
    expect(screen.queryByText("Search")).toBeNull();
  });

  it("keeps the Event spend page inside the frame and marks it as the current item", () => {
    open("/events/spend");
    expect(screen.getByText("Spend page")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Event spend" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Approvals" })).not.toHaveAttribute("aria-current");
  });

  it("keeps a single request inside the frame, where an email's link opens", () => {
    open("/approvals/abc-123");
    expect(screen.getByText("One request")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Approvals" })).toBeInTheDocument();
  });

  it.each(["/approvals/abc/def", "/approvals-x", "/events/approvals/abc", "/events/spend/x", "/events/abc"])("still sends %s to /approvals", (path) => {
    open(path);
    expect(screen.getByText("Approvals page")).toBeInTheDocument();
  });

  it.each(["/", "/events", "/accounts", "/deals/1", "/settings/team", "/marketing", "/partners/my-day"])("sends %s to /approvals", (path) => {
    open(path);
    expect(screen.getByText("Approvals page")).toBeInTheDocument();
    expect(screen.queryByText("Some other page")).toBeNull();
  });

  it("shows who is signed in with a role, and a visible way to sign out", () => {
    open("/approvals");
    const chip = screen.getByTestId("finance-account-chip");
    expect(chip).toHaveTextContent("Fiona Finance");
    expect(chip).toHaveTextContent(/finance/i);
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(logout).toHaveBeenCalled();
  });

  it("marks the current item clearly and lets the menu wrap rather than cut words", () => {
    open("/approvals/abc");
    expect(screen.getByRole("link", { name: "Approvals" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Approvals" }).className).toContain("text-accent");
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(nav.innerHTML).not.toContain("truncate");
    expect(nav.querySelectorAll("a")).toHaveLength(2);
  });
});
