import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ terms: vi.fn() }));
vi.mock("@/shared/api/generated/prospects/prospects", () => ({ useGetSearchTerms: api.terms }));

import { SearchTerms } from "./SearchTerms";
import { termsOf, withoutTerm } from "./searchTerms";

describe("several accounts in one search", () => {
  api.terms.mockReturnValue({ data: undefined });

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
    render(<SearchTerms value="LabVantage, Coupa, Docebo" onChange={change} broad={false} onBroad={vi.fn()} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    fireEvent.click(screen.getByRole("button", { name: "Stop searching for Coupa" }));
    expect(change).toHaveBeenCalledWith("LabVantage,Docebo");
  });

  it("shows nothing for one account", () => {
    const { container } = render(<SearchTerms value="LabVantage" onChange={vi.fn()} broad={false} onBroad={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("says how many people each name found, flags a name no account has, and adds it up", () => {
    api.terms.mockReturnValue({ data: [{ term: "PROS", accounts: 1, people: 12 }, { term: "Nonesuch", accounts: 0, people: 0 }, { term: "Acme", accounts: 2, people: 5 }] });
    render(<SearchTerms value="PROS, Nonesuch, Acme" onChange={vi.fn()} broad={false} onBroad={vi.fn()} />);
    expect(screen.getByText("not found")).toBeTruthy();
    expect(screen.getByText("5 · 2 accounts")).toBeTruthy();
    expect(screen.getByText(/3 names, 2 found. Not found: Nonesuch/)).toBeTruthy();
  });

  it("Match names exactly is on by default and unticking it asks for the broad word search", () => {
    const broad = vi.fn();
    api.terms.mockReturnValue({ data: undefined });
    render(<SearchTerms value="PROS, Acme" onChange={vi.fn()} broad={false} onBroad={broad} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Match names exactly" }));
    expect(broad).toHaveBeenCalledWith(true);
  });

  it("with the broad search it shows no counts and says what it matches", () => {
    render(<SearchTerms value="PROS, Acme" onChange={vi.fn()} broad onBroad={vi.fn()} />);
    expect(screen.getByText(/Matching words anywhere/)).toBeTruthy();
  });
});
