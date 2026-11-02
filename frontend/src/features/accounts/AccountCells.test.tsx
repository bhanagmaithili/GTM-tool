import { render as show, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { FitTag, IntentCell, PeopleCell } from "./AccountCells";

const render = (element: ReactElement) =>
  show(element, { wrapper: ({ children }) => <MemoryRouter><TooltipProvider>{children}</TooltipProvider></MemoryRouter> });

const noIntent = { agent_intent_score: null, agent_intent_trend: null, high_intent_title: null, intent: null, intent_score: null };

describe("FitTag", () => {
  it("shows Sourcing 1's tier and fit when it has run", () => {
    render(<FitTag account={{ sourcing_tier: "A", sourcing_fit: 8, icp_score: 30, icp_tier: "monitor" }} />);
    expect(screen.getByText("Tier A · 8/10")).toBeInTheDocument();
    expect(screen.queryByText(/Old/)).not.toBeInTheDocument();
  });

  it("labels the old scorer's word as old", () => {
    render(<FitTag account={{ sourcing_tier: null, sourcing_fit: null, icp_score: 72, icp_tier: "hot" }} />);
    expect(screen.getByText("Old: hot")).toBeInTheDocument();
  });

  it("never shows a zero: it says the account isn't researched", () => {
    render(<FitTag account={{ sourcing_tier: null, sourcing_fit: null, icp_score: 0, icp_tier: "cold" }} />);
    expect(screen.getByText("Not researched")).toBeInTheDocument();
  });
});

describe("IntentCell", () => {
  it("is one line of words, with the agent's mark for an alert", () => {
    render(<IntentCell account={{ ...noIntent, agent_intent_score: 8, agent_intent_trend: "up", high_intent_title: "New VP", intent: "hot", intent_score: 74 }} />);
    expect(screen.getByText("High")).toBeInTheDocument();
    expect(screen.getByText("alert")).toBeInTheDocument();
    expect(screen.queryByText(/8\/10/)).not.toBeInTheDocument();
  });

  it("never passes Recotap off as Intent 1's answer", () => {
    render(<IntentCell account={{ ...noIntent, intent: "hot", intent_score: 90 }} />);
    expect(screen.getByText("—")).toBeInTheDocument();
    expect(screen.queryByText("High")).not.toBeInTheDocument();
  });
});

describe("PeopleCell", () => {
  it("calls fewer than three thin", () => {
    render(<PeopleCell account={{ id: "a1", prospect_count: 2 }} from="" />);
    expect(screen.getByText("· thin")).toBeInTheDocument();
  });

  it("says nothing more with three or more", () => {
    render(<PeopleCell account={{ id: "a1", prospect_count: 3 }} from="" />);
    expect(screen.queryByText("· thin")).not.toBeInTheDocument();
  });
});
