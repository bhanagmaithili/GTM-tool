import { render as show, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { describe, expect, it } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { FitTag, IntentCell } from "./AccountCells";

const render = (element: ReactElement) => show(element, { wrapper: TooltipProvider });

const noIntent = { agent_intent_score: null, agent_intent_trend: null, high_intent_title: null, intent: null, intent_score: null, journey_stage: null };

describe("FitTag", () => {
  it("shows Sourcing 1's tier and fit when it has run", () => {
    render(<FitTag account={{ sourcing_tier: "A", sourcing_fit: 8, icp_score: 30 }} />);
    expect(screen.getByText("Tier A · 8/10")).toBeInTheDocument();
    expect(screen.queryByText(/Old fit/)).not.toBeInTheDocument();
  });

  it("labels the old scorer's number as old", () => {
    render(<FitTag account={{ sourcing_tier: null, sourcing_fit: null, icp_score: 72 }} />);
    expect(screen.getByText("Old fit 72")).toBeInTheDocument();
  });

  it("says when nothing has scored it", () => {
    render(<FitTag account={{ sourcing_tier: null, sourcing_fit: null, icp_score: null }} />);
    expect(screen.getByText("Unscored")).toBeInTheDocument();
  });
});

describe("IntentCell", () => {
  it("leads with Intent 1 and an open alert, with Recotap beneath as an input", () => {
    render(<IntentCell account={{ ...noIntent, agent_intent_score: 8, agent_intent_trend: "rising", high_intent_title: "New VP", intent: "hot", intent_score: 74, journey_stage: "Consideration" }} />);
    expect(screen.getByText("High intent")).toBeInTheDocument();
    expect(screen.getByText("8/10 · rising")).toBeInTheDocument();
    expect(screen.getByText("Recotap Hot 74 · Consideration")).toBeInTheDocument();
  });

  it("never passes Recotap off as Intent 1's score", () => {
    render(<IntentCell account={{ ...noIntent, intent: "warm", intent_score: 50 }} />);
    expect(screen.getByText("Recotap Warm 50")).toBeInTheDocument();
    expect(screen.queryByText(/\/10/)).not.toBeInTheDocument();
  });

  it("is blank with nothing to say", () => {
    render(<IntentCell account={noIntent} />);
    expect(screen.getByText("—")).toBeInTheDocument();
  });
});
