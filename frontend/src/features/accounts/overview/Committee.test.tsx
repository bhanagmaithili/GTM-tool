import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { Committee } from "./Committee";

let engagement: unknown;
vi.mock("@/shared/api/generated/accounts/accounts", () => ({ useGetAccountEngagement: () => ({ data: engagement, isLoading: false }) }));

const person = (id: string, name: string, title: string | null, touched = true) => ({
  id, name, title, last_touch_at: touched ? "2026-10-01T00:00:00Z" : null, rep_touches: touched ? 2 : 0, client_touches: 0, sequence_status: null, touches_from_us: touched ? 2 : 0, touches_from_them: 0,
});
const role = (persona: string, label: string, people: unknown[]) => ({ persona, label, hint: null, people });
const wrap = ({ children }: { children: ReactNode }) => (
  <MemoryRouter>
    <TooltipProvider>{children}</TooltipProvider>
  </MemoryRouter>
);
const show = (openTab = vi.fn()) => render(<Committee account={{ id: "a1", name: "Acme" }} openTab={openTab} />, { wrapper: wrap });
const base = { missing_roles: [], prospects: 3, untouched: 0, relationships: [] };

describe("Committee", () => {
  beforeEach(() => {
    engagement = undefined;
  });

  it("says senior people aren't tagged, in gray, instead of no one yet", () => {
    const openTab = vi.fn();
    const seniors = [person("p1", "Jordan Vale", "VP Services"), person("p2", "Riley Lund", "Chief Customer Officer"), person("p3", "Casey Kerr", "Head of Onboarding")];
    engagement = { ...base, committee: [role("economic_buyer", "Economic Buyer", []), role("champion", "Champion", []), role("unknown", "Unknown", seniors)] };
    show(openTab);

    const note = screen.getByText(/Not tagged yet: 3 senior people have no role/);
    expect(note).toHaveClass("text-fg-muted");
    expect(screen.queryByText("No one yet")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Tag roles/ }));
    expect(openTab).toHaveBeenCalledWith("prospects");
  });

  it("says no one yet in amber when nobody untagged could fill the role", () => {
    engagement = { ...base, committee: [role("economic_buyer", "Economic Buyer", []), role("champion", "Champion", [person("p1", "Jordan Vale", "Manager")]), role("unknown", "Unknown", [person("p2", "Riley Lund", "Analyst")])] };
    show();

    expect(screen.getByText("No one yet")).toHaveClass("text-warning");
  });

  it("marks who hasn't been reached in amber", () => {
    engagement = { ...base, untouched: 1, committee: [role("economic_buyer", "Economic Buyer", [person("p1", "Jordan Vale", "VP", false)])] };
    show();

    expect(screen.getByText("Not reached")).toHaveClass("text-warning");
    expect(screen.getByText(/1 not reached/)).toBeInTheDocument();
  });

  it("shows at most 8 people across the roles, then the link to all of them", () => {
    const many = Array.from({ length: 12 }, (_, index) => person(`p${index}`, `Person ${index}`, "Manager"));
    engagement = { ...base, prospects: 12, committee: [role("champion", "Champion", many)] };
    show();

    expect(screen.getAllByRole("link")).toHaveLength(8);
    expect(screen.getByRole("button", { name: /See all 12 people/ })).toBeInTheDocument();
  });

  it("counts everyone the People tab lists, and says how many are rejected", () => {
    engagement = { ...base, prospects: 8, rejected: 8, committee: [] };
    show();
    expect(screen.getByRole("button", { name: "See all 8 people (8 rejected) →" })).toBeInTheDocument();
  });

  it("shares the 8 across roles, so a big role leaves no other role empty", () => {
    const openTab = vi.fn();
    const buyers = Array.from({ length: 10 }, (_, index) => person(`b${index}`, `Buyer ${index}`, "VP"));
    const champions = Array.from({ length: 3 }, (_, index) => person(`c${index}`, `Champion ${index}`, "Director"));
    const adjacent = [person("a0", "Adjacent 0", "Manager")];
    engagement = { ...base, prospects: 14, committee: [role("economic_buyer", "Economic Buyer", buyers), role("champion", "Champion", champions), role("adjacent", "Adjacent", adjacent)] };
    show(openTab);

    expect(screen.getAllByRole("link")).toHaveLength(8);
    expect(screen.getByText("Buyer 3")).toBeInTheDocument();
    expect(screen.queryByText("Buyer 4")).not.toBeInTheDocument();
    expect(screen.getByText("Champion 2")).toBeInTheDocument();
    expect(screen.getByText("Adjacent 0")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "+6 more" }));
    expect(openTab).toHaveBeenCalledWith("prospects");
  });

  it("folds untagged people into one row until asked", () => {
    engagement = { ...base, committee: [role("unknown", "Unknown", [person("p1", "Jordan Vale", "Manager")])] };
    show();

    expect(screen.queryByText("Jordan Vale")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "1 person" }));
    expect(screen.getByText("Jordan Vale")).toBeInTheDocument();
  });
});
