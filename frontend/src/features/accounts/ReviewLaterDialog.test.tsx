import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { ReviewLaterDialog } from "./ReviewLaterDialog";

const mutate = vi.hoisted(() => vi.fn());
vi.mock("@/shared/api/generated/accounts/accounts", () => ({
  getGetAccountReviewLaterQueryKey: () => ["later"],
  useSetAccountReviewLater: () => ({ mutate, isPending: false }),
}));

const show = (current?: string) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <ReviewLaterDialog account={{ id: "a1", name: "Acme" }} current={current} onClose={vi.fn()} />
      </TooltipProvider>
    </QueryClientProvider>,
  );

describe("ReviewLaterDialog", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-11-01T12:00:00") });
    mutate.mockClear();
  });
  afterEach(() => vi.useRealTimers());

  it("starts three months out and offers six", async () => {
    show();
    expect(screen.getByLabelText("Review on")).toHaveValue("2027-02-01");

    await userEvent.click(screen.getByRole("button", { name: "6 months" }));
    await userEvent.type(screen.getByRole("textbox", { name: /Comment/ }), "Budget freeze");
    await userEvent.click(screen.getByRole("button", { name: "Set aside" }));

    expect(mutate).toHaveBeenCalledWith({ accountId: "a1", data: { on: "2027-05-01", note: "Budget freeze" } });
  });

  it("starts from the date it already has", () => {
    show("2027-03-15");
    expect(screen.getByLabelText("Review on")).toHaveValue("2027-03-15");
  });
});
