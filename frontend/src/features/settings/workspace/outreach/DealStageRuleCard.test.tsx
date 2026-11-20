import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DealStageRuleCard } from "./DealStageRuleCard";

const api = vi.hoisted(() => ({ asked: vi.fn(), data: {} as object }));
let me: object = {};
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  useGetDealStageRule: () => {
    api.asked();
    return { data: api.data, isLoading: false, error: null };
  },
}));
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: me }) }));

const row = (label: string) => screen.getByText(label).closest("div")!.parentElement!;

describe("Demo and Qualified lead rule card", () => {
  beforeEach(() => {
    api.asked.mockReset();
    api.data = { on: false, would_pause: 12, would_end: 1, would_ask: 0, accounts: 9, capped: false };
    me = { id: "u1", role: "admin", is_admin: true };
  });

  it("isn't there for anyone but an admin, and doesn't even ask for the count", () => {
    me = { id: "u2", role: "ae", is_admin: false };
    const { container } = render(<DealStageRuleCard />);
    expect(container).toBeEmptyDOMElement();
    expect(api.asked).not.toHaveBeenCalled();
  });

  it("tells an admin it is off and what it would do right now, with nothing to switch", () => {
    render(<DealStageRuleCard />);
    expect(screen.getByText("Off")).toBeInTheDocument();
    expect(screen.getByText("12 campaigns")).toBeInTheDocument();
    expect(screen.getByText("1 campaign")).toBeInTheDocument();
    expect(screen.getByText("If it ran now it would pause")).toBeInTheDocument();
    expect(screen.queryByRole("switch")).not.toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(row("Accounts")).toBeTruthy();
  });

  it("says so when it is on, and when a count stopped at the most one pass takes", () => {
    api.data = { on: true, would_pause: 500, would_end: 0, would_ask: 3, accounts: 40, capped: true };
    render(<DealStageRuleCard />);
    expect(screen.getByText("On")).toBeInTheDocument();
    expect(screen.getByText("500 campaigns or more")).toBeInTheDocument();
    expect(screen.getByText("At its next run it will pause")).toBeInTheDocument();
  });

  it("shows Partnerships' own rule beside Sales', with its own state and its pause and end counts apart", () => {
    api.data = { on: true, would_pause: 0, would_end: 0, would_ask: 0, accounts: 0, capped: false, partner: { on: false, would_pause: 4, would_end: 7, would_ask: 2, accounts: 3, capped: false } };
    render(<DealStageRuleCard />);
    expect(screen.getByText("On")).toBeInTheDocument(); // Sales
    expect(screen.getByText("Off")).toBeInTheDocument(); // Partnerships
    expect(screen.getByText("Partnerships: if it ran now it would pause")).toBeInTheDocument();
    expect(screen.getByText("4 campaigns")).toBeInTheDocument();
    expect(screen.getByText("Partnerships: and it would end")).toBeInTheDocument();
    expect(screen.getByText("7 campaigns")).toBeInTheDocument();
    expect(screen.getByText("Partnerships: Resume tasks it would raise")).toBeInTheDocument();
    expect(screen.getByText("Partnerships: accounts")).toBeInTheDocument();
    expect(screen.queryByRole("switch")).not.toBeInTheDocument();
  });
});
