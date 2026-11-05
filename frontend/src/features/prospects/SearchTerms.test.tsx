import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { SearchTerms } from "./SearchTerms";
import { termsOf, withoutTerm } from "./searchTerms";

describe("several accounts in one search", () => {
  it("splits on commas, semicolons and new lines, keeps a name's spaces, and counts a repeat once", () => {
    expect(termsOf("LabVantage, Coupa;Docebo\nSure Co,  coupa ,Coupa")).toEqual(["LabVantage", "Coupa", "Docebo", "Sure Co", "coupa"]);
    expect(termsOf("")).toEqual([]);
    expect(termsOf(",;")).toEqual([]);
  });

  it("allows well over five", () => {
    expect(termsOf(Array.from({ length: 12 }, (_, i) => `Account ${i}`).join(","))).toHaveLength(12);
  });

  it("writes what's left the way the link carries it", () => {
    expect(withoutTerm("LabVantage, Coupa; Docebo", "Coupa")).toBe("LabVantage,Docebo");
  });

  it("shows a chip for each of two or more accounts, and takes one out", () => {
    const change = vi.fn();
    render(<SearchTerms value="LabVantage, Coupa, Docebo" onChange={change} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    fireEvent.click(screen.getByRole("button", { name: "Stop searching for Coupa" }));
    expect(change).toHaveBeenCalledWith("LabVantage,Docebo");
  });

  it("shows nothing for one account", () => {
    const { container } = render(<SearchTerms value="LabVantage" onChange={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });
});
