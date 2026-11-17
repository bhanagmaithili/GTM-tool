import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { ReviewLoadCard } from "./ReviewLoadCard";

let rows: { channel: string | null; program: string | null; expected_runs: number; in_review: number; in_review_mine: number }[] = [];
vi.mock("@/shared/api/generated/content/content", () => ({ useGetReviewLoad: () => ({ data: { week_start: "2026-11-16", week_end: "2026-11-22", rows } }) }));

describe("ReviewLoadCard", () => {
  it("says what the week will start and what waits for review, and shows nothing when there is neither", () => {
    rows = [{ channel: "Pillar pages", program: "be-found", expected_runs: 3, in_review: 2, in_review_mine: 1 }, { channel: "Comparison pages", program: "be-found", expected_runs: 1, in_review: 0, in_review_mine: 0 }];
    const { container, rerender } = render(<MemoryRouter><ReviewLoadCard /></MemoryRouter>);
    expect(screen.getByText(/Expected: 3 Pillar pages, 1 Comparison pages/)).toBeInTheDocument();
    expect(screen.getByText(/Waiting for review now: 2/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /open Review/ })).toHaveAttribute("href", "/marketing/review-send");
    rows = [];
    rerender(<MemoryRouter><ReviewLoadCard /></MemoryRouter>);
    expect(container).toBeEmptyDOMElement();
  });
});
