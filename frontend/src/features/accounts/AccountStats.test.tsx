import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { describe, expect, it, vi } from "vitest";

import type { AccountSummary } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { AccountStats } from "./AccountStats";
import { blankListState } from "./useAccountListState";

const show = (element: ReactElement) => render(element, { wrapper: ({ children }) => <TooltipProvider>{children}</TooltipProvider> });
// As production looked: tiers and Engaged at 0, which used to read as "nothing is good".
const summary = { total: 746, prospects: 8000, tier_a: 0, tier_b: 6, engaged: 0, intent_high: 109, never_touched: 192, unresolved_domains: 0 } as AccountSummary;

describe("AccountStats", () => {
  it("shows the total and people, and only counts above zero", () => {
    show(<AccountStats summary={summary} state={blankListState()} update={vi.fn()} />);

    expect(screen.getByText("746")).toBeInTheDocument();
    expect(screen.getByText("people at these accounts")).toBeInTheDocument(); // everyone there, not who answered
    expect(screen.getByRole("button", { name: /109 high intent/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /192 never touched/ })).toBeInTheDocument();
    expect(screen.queryByText(/no real domain/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Tier|Engaged/)).not.toBeInTheDocument();
  });

  it("filters to a count on click, and clears it on the next", () => {
    const update = vi.fn();
    const { rerender } = show(<AccountStats summary={summary} state={blankListState()} update={update} />);

    fireEvent.click(screen.getByRole("button", { name: /192 never touched/ }));
    expect(update).toHaveBeenLastCalledWith({ touched: "never" });

    rerender(<AccountStats summary={summary} state={{ ...blankListState(), touched: "never" }} update={update} />);
    fireEvent.click(screen.getByRole("button", { name: /192 never touched/ }));
    expect(update).toHaveBeenLastCalledWith({ touched: "" });
  });

  it("keeps an active count in sight even at zero, so it can be cleared", () => {
    show(<AccountStats summary={summary} state={{ ...blankListState(), unresolved: "true" }} update={vi.fn()} />);

    expect(screen.getByRole("button", { name: /0 no real domain/ })).toHaveAttribute("aria-pressed", "true");
  });
});
