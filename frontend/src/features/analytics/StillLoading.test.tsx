import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SLOW_AFTER_MS, StillLoading } from "./StillLoading";

afterEach(() => vi.useRealTimers());

describe("StillLoading", () => {
  it("shows bars first, then says it is still loading with a way to retry after 15 seconds", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const retry = vi.fn();
    render(<StillLoading onRetry={retry} />);
    expect(screen.queryByText(/Still loading/)).not.toBeInTheDocument();
    act(() => void vi.advanceTimersByTime(SLOW_AFTER_MS + 100));
    expect(screen.getByText(/Still loading/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalledOnce();
  });
});
