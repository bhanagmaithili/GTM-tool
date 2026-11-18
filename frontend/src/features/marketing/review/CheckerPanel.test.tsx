import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { CheckerPanel, CheckerTag } from "./CheckerPanel";

const piece = (extra: Record<string, unknown>) => ({ id: "p1", ...extra }) as unknown as ContentPieceDetail;

describe("CheckerPanel", () => {
  it("shows nothing when the Checker said nothing", () => {
    const { container } = render(<CheckerPanel piece={piece({})} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows a fail in red as an alert, with each issue and its excerpt", () => {
    render(<CheckerPanel piece={piece({ check_verdict: "fail", check_at: "2026-11-17T05:00:00", check_issues: [{ rule: "Unsupported claim", excerpt: "cuts onboarding by 90%", severity: "high" }] })} />);
    expect(screen.getByText("Checker: fail")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(/fails/);
    expect(screen.getByText("Unsupported claim")).toBeInTheDocument();
    expect(screen.getByText(/cuts onboarding by 90%/)).toBeInTheDocument();
  });

  it("puts the Checker's note for the approver first, then each issue with its place and fix", () => {
    render(<CheckerPanel piece={piece({ check_verdict: "fail", check_summary: "Two blocking problems.", check_issues: [{ rule: "No internal links", excerpt: "", severity: "fail", fix: "Add two links", location: "body" }] })} />);
    expect(screen.getByText("Two blocking problems.")).toBeInTheDocument();
    expect(screen.getByText(/Fix: Add two links/)).toBeInTheDocument();
    expect(screen.getByText(/body/)).toBeInTheDocument();
  });

  it("shows a pass without an alert", () => {
    render(<CheckerPanel piece={piece({ check_verdict: "pass", check_issues: [] })} />);
    expect(screen.getByText("Checker: pass")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("says so when the Checker gave issues but no verdict", () => {
    render(<CheckerPanel piece={piece({ check_verdict: null, check_issues: [{ rule: "Tone", excerpt: "", severity: "" }] })} />);
    expect(screen.getByText("No verdict")).toBeInTheDocument();
    expect(screen.getByText("Tone")).toBeInTheDocument();
  });

  it("tags only a flag or a fail in the list", () => {
    const { rerender } = render(<CheckerTag piece={{ check_verdict: "pass" }} />);
    expect(screen.queryByText(/Checker/)).not.toBeInTheDocument();
    rerender(<CheckerTag piece={{ check_verdict: "flag" }} />);
    expect(screen.getByText("Checker: flag")).toBeInTheDocument();
  });
});
