import { act, render, renderHook, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";

import { BackToSequences } from "./BackToSequences";
import { useListFilters } from "./useListFilters";

describe("Back to the sequences list", () => {
  beforeEach(() => window.sessionStorage.clear());

  it("is a plain, named link to the list above the sequence's name", () => {
    render(
      <MemoryRouter>
        <BackToSequences />
      </MemoryRouter>,
    );
    const back = screen.getByRole("link", { name: "Back to sequences" });
    expect(back.getAttribute("href")).toBe("/sequences");
    expect(back.textContent).toContain("Back to sequences");
  });

  it("finds the list as it was left: its filter and its search", () => {
    const first = renderHook(() => useListFilters());
    expect(first.result.current.scope).toBe("all");
    act(() => {
      first.result.current.setScope("mine");
      first.result.current.setQuery("enterprise");
    });
    first.unmount(); // off to a sequence
    const back = renderHook(() => useListFilters());
    expect([back.result.current.scope, back.result.current.query]).toEqual(["mine", "enterprise"]);
  });

  it("starts fresh when what was kept makes no sense", () => {
    window.sessionStorage.setItem("sequences.list", "{not json");
    expect(renderHook(() => useListFilters()).result.current.scope).toBe("all");
    window.sessionStorage.setItem("sequences.list", JSON.stringify({ scope: "everyone", query: 7 }));
    const found = renderHook(() => useListFilters()).result.current;
    expect([found.scope, found.query]).toEqual(["all", ""]);
  });
});
