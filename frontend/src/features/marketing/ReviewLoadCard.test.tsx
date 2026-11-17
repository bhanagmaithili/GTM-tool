import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { ReviewLoadCard } from "./ReviewLoadCard";
import { weekDay } from "./reviewLoad";

const state: { error: boolean; rows: unknown[]; weeks: string[] } = { error: false, rows: [], weeks: [] };
vi.mock("@/shared/api/generated/content/content", () => ({
  useGetReviewLoad: (params: { week: string }) => {
    state.weeks.push(params.week);
    return { data: { week_start: "2026-11-16", week_end: "2026-11-22", rows: state.rows }, isLoading: false, error: state.error ? new Error("403") : null };
  },
}));

const show = () => render(<MemoryRouter><ReviewLoadCard /></MemoryRouter>);

describe("ReviewLoadCard", () => {
  it("lists each channel with due, in review and waiting-for-you, linked to the channel's sequences", () => {
    state.error = false;
    state.rows = [{ program: "Brand", channel: "LinkedIn company page", expected_runs: 3, in_review: 2, in_review_mine: 1 }];
    show();
    expect(screen.getByRole("link", { name: "Brand · LinkedIn company page" })).toHaveAttribute("href", "/marketing/sequences?channel=LinkedIn%20company%20page");
    expect(screen.getByText("3")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "2" })).toHaveAttribute("href", "/marketing/review-send");
    expect(screen.getByText("1")).toBeInTheDocument();
  });

  it("says so when nothing is due and moves a week when asked", () => {
    state.error = false;
    state.rows = [];
    state.weeks = [];
    show();
    expect(screen.getByText("Nothing expected or waiting this week.")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Next week"));
    expect(state.weeks[state.weeks.length - 1]).toBe(weekDay(1));
  });

  it("shows a plain error line (and keeps the card) when the data can't be loaded", () => {
    state.error = true;
    show();
    expect(screen.getByText("Review load could not be loaded.")).toBeInTheDocument();
    expect(screen.getByLabelText("Next week")).toBeInTheDocument();
  });
});
