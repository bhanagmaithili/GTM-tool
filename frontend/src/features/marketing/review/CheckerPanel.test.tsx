import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { CheckerPanel, CheckerTag } from "./CheckerPanel";
import { checkHighlights } from "./checkHighlights";

const piece = (extra: Record<string, unknown>) => ({ id: "p1", ...extra }) as unknown as ContentPieceDetail;

describe("CheckerPanel", () => {
  it("shows nothing when the Checker said nothing", () => {
    const { container } = render(<CheckerPanel piece={piece({})} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows a fail in red as an alert, with each issue and its excerpt", () => {
    render(<CheckerPanel piece={piece({ check_verdict: "fail", check_at: "2026-11-17T05:00:00", check_issues: [{ rule: "Unsupported claim", excerpt: "cuts onboarding by 90%", severity: "high" }] })} />);
    expect(screen.getByText("Checker: failed")).toBeInTheDocument();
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

  it("says which checker the channel named, and says nothing for None", () => {
    const { rerender } = render(<CheckerPanel piece={piece({ check_verdict: "pass", check_issues: [], checker_label: "Long-form checker" })} />);
    expect(screen.getByText("Checked by: Long-form checker (set on the channel).")).toBeInTheDocument();
    rerender(<CheckerPanel piece={piece({ check_verdict: "pass", check_issues: [], checker_label: null })} />);
    expect(screen.queryByText(/Checked by/)).not.toBeInTheDocument();
    expect(screen.getByText("Checker: passed")).toBeInTheDocument(); // the pipeline's own check part is still shown, just not labelled
  });

  it("shows a pass without an alert", () => {
    render(<CheckerPanel piece={piece({ check_verdict: "pass", check_issues: [] })} />);
    expect(screen.getByText("Checker: passed")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("says one thing when the Checker gave issues but no verdict: not run yet, no result beside it", () => {
    render(<CheckerPanel piece={piece({ check_verdict: null, check_summary: "Two problems.", check_at: "2026-11-17T05:00:00", checker_label: "Long-form checker", check_issues: [{ rule: "Tone", excerpt: "", severity: "" }], check_rows: [{ result: "fail" }] })} />);
    expect(screen.getByText("Checker: not run yet")).toBeInTheDocument();
    expect(screen.queryByText("Tone")).not.toBeInTheDocument();
    expect(screen.queryByText("Two problems.")).not.toBeInTheDocument();
    expect(screen.queryByText(/Checked by/)).not.toBeInTheDocument();
    expect(screen.queryByText(/The Checker (found|flagged|says)/)).not.toBeInTheDocument();
  });

  it("never shows 'not run yet' next to a result", () => {
    for (const verdict of ["pass", "flag", "fail"]) {
      const { unmount } = render(<CheckerPanel piece={piece({ check_verdict: verdict, check_issues: [], checker_label: "Long-form checker" })} />);
      expect(screen.queryByText("Checker: not run yet")).not.toBeInTheDocument();
      expect(screen.getByText(/^Checker: /)).toBeInTheDocument();
      unmount();
    }
  });

  it("a piece that can be re-checked but was never checked says only 'not run yet' (plus the Re-check button)", () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <CheckerPanel piece={piece({ check_verdict: null, can_recheck: true, checker_label: "Long-form checker" })} />
      </QueryClientProvider>,
    );
    expect(screen.getByText("Checker: not run yet")).toBeInTheDocument();
    expect(screen.queryByText(/Checked by/)).not.toBeInTheDocument();
  });


  it("tags only a flag or a fail in the list", () => {
    const { rerender } = render(<CheckerTag piece={{ check_verdict: "pass" }} />);
    expect(screen.queryByText(/Checker/)).not.toBeInTheDocument();
    rerender(<CheckerTag piece={{ check_verdict: "flag" }} />);
    expect(screen.getByText("Checker: flagged")).toBeInTheDocument();
  });
});

const ROWS = [
  { id: "C4", name: "Voice", result: "warn", flags: [{ issue: "Passive phrasing", fix: "Use the active voice", evidence: "was reduced by the team", location: "Section 2" }] },
  { id: "C5", name: "Sourcing", result: "fail", flags: [{ issue: 'Uses "only" without a source', fix: "Add a source or drop the word", evidence: "only 6 weeks", location: "Intro" }] },
  { id: "C7", name: "Internal links", result: "fail", flags: [{ issue: "No internal links; at least two required", fix: "Link two live pages", evidence: "", location: "Body" }] },
  { id: "C1", name: "Headline", result: "pass", flags: [] },
  { id: "C2", name: "Length", result: "pass", flags: [] },
];
const real = () => piece({ check_verdict: "fail", check_summary: "Two things to fix before this goes out.", check_issues: [{ rule: "Passive phrasing", excerpt: "x", severity: "warn" }], check_rows: ROWS });

describe("CheckerPanel in plain words", () => {
  it("puts the summary first, then one row per fail or warning, fails before warnings", () => {
    render(<CheckerPanel piece={real()} />);
    const text = screen.getByRole("region", { name: "Checker" }).textContent ?? "";
    expect(text.indexOf("Two things to fix")).toBeLessThan(text.indexOf("C5 · Sourcing"));
    expect(text.indexOf("C5 · Sourcing")).toBeLessThan(text.indexOf("C4 · Voice"));
    expect(within(screen.getByRole("list", { name: "Checks to look at" })).getAllByRole("listitem")).toHaveLength(3);
    expect(screen.getByText("C7 · Internal links")).toBeInTheDocument();
    expect(screen.getByText("Where: Intro")).toBeInTheDocument();
    expect(screen.getByText('Uses "only" without a source')).toBeInTheDocument();
    expect(screen.getByText("Fix: Add a source or drop the word")).toBeInTheDocument();
  });

  it("says the one Checker line with the count of failed checks out of all, the same as My day, the rows and History", () => {
    render(<CheckerPanel piece={real()} />);
    expect(screen.getByText("Checker: 2 of 5 checks failed")).toBeInTheDocument();
    render(<CheckerTag piece={real()} />);
    expect(screen.getAllByText("Checker: 2 of 5 checks failed")).toHaveLength(2);
  });

  it("highlights the flagged quote and shows no quote when there is none", () => {
    const { container } = render(<CheckerPanel piece={real()} />);
    expect([...container.querySelectorAll("mark")].map((m) => m.textContent)).toEqual(["only 6 weeks", "was reduced by the team"]);
    expect(container.querySelectorAll("blockquote")).toHaveLength(2);
  });

  it("folds the passed checks away, collapsed until opened", () => {
    const { container } = render(<CheckerPanel piece={real()} />);
    const details = container.querySelector("details") as HTMLDetailsElement;
    expect(details.open).toBe(false);
    expect(screen.getByText("2 checks passed")).toBeInTheDocument();
    expect(details).toHaveTextContent("C1 · Headline");
  });

  it("lists each passed check with a mark, its name and what it verified once opened", () => {
    const rows = [
      { id: "C5", name: "Claims rules", meaning: "No guarantees, and no 'only' without a source.", result: "fail", flags: [{ issue: "Uses only", fix: "Source it", evidence: "only 6 weeks", location: "Intro" }] },
      { id: "C1", name: "Facts", meaning: "Every claim traces to a source.", result: "pass", flags: [] },
      { id: "C3", name: "Placeholders", meaning: "", result: "pass", flags: [] },
      { id: "C99", name: "", result: "pass", flags: [] },
    ];
    render(<CheckerPanel piece={{ ...real(), check_rows: rows } as never} />);
    expect(screen.getByText("3 checks passed")).toBeInTheDocument();
    const list = screen.getByRole("list", { name: "Checks that passed" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(3);
    expect(list).toHaveTextContent("C1 · Facts: Every claim traces to a source.");
    expect(list).toHaveTextContent("C3 · Placeholders");
    expect(list).toHaveTextContent("C99");
    expect(list.textContent).not.toContain("C3 · Placeholders:");
  });

  it("does not show the old flat issue list when it has the rows, and still blocks nothing", () => {
    render(<CheckerPanel piece={real()} />);
    expect(screen.queryByText("Passive phrasing", { selector: "span" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("lists the quotes the Checker flagged, once each, for the preview to mark", () => {
    expect(checkHighlights(real())).toEqual(["was reduced by the team", "only 6 weeks", "x"]);
    expect(checkHighlights({})).toEqual([]);
  });

  it("shows any check the Checker sends, e.g. C11 Guidelines and a C4 hedging flag, with no list of known ids", () => {
    const rows = [
      { id: "C4", name: "Voice", result: "warn", flags: [{ issue: "Hedging: 'might', 'could possibly'", fix: "State it plainly", evidence: "could possibly help", location: "Section 1" }] },
      { id: "C11", name: "Guidelines", result: "warn", flags: [{ issue: "Breaks the channel guideline: no exclamation marks", fix: "Remove the exclamation mark", evidence: "Ship faster!", location: "Intro" }] },
      { id: "C99", name: "Brand new check", result: "fail", flags: [{ issue: "Something new", fix: "", evidence: "", location: "" }] },
    ];
    const { container } = render(<CheckerPanel piece={piece({ check_verdict: "flag", check_rows: rows })} />);
    expect(screen.getByText("C11 · Guidelines")).toBeInTheDocument();
    expect(screen.getByText("Where: Intro")).toBeInTheDocument();
    expect(screen.getByText("Breaks the channel guideline: no exclamation marks")).toBeInTheDocument();
    expect(screen.getByText("Ship faster!")).toBeInTheDocument();
    expect(screen.getByText("Fix: Remove the exclamation mark")).toBeInTheDocument();
    expect(screen.getByText("C4 · Voice")).toBeInTheDocument();
    expect(screen.getByText("Hedging: 'might', 'could possibly'")).toBeInTheDocument();
    expect(screen.getByText("C99 · Brand new check")).toBeInTheDocument();
    expect(screen.getAllByText("Warning")).toHaveLength(2);
    expect(container.querySelectorAll("mark")).toHaveLength(2);
  });
});
