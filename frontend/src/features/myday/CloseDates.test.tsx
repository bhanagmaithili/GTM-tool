import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { CloseDate } from "@/shared/api/generated/model";
import { CloseDates } from "./CloseDates";

const deal = (over: Partial<CloseDate>): CloseDate => ({
  id: "d1",
  name: "Gringotts - Beacon",
  account: { id: "a1", name: "Gringotts" },
  stage: "poc_wip",
  stage_label: "POC WIP",
  value: 40000,
  currency: "USD",
  close_date: "2026-09-30",
  ...over,
});

function show(deals: CloseDate[], canAct: boolean, onSnooze = () => undefined) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <CloseDates deals={deals} canAct={canAct} onSnooze={onSnooze} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("CloseDates", () => {
  it("asks for a new date on each deal, offers to clear a passed one, and can wait a week", () => {
    const onSnooze = vi.fn();
    show([deal({}), deal({ id: "d2", name: "Ollivanders - Beacon", close_date: null })], true, onSnooze);
    expect(screen.getByText(/^Was due to close/)).toBeInTheDocument();
    expect(screen.getByText("No close date")).toBeInTheDocument();
    const save = screen.getAllByRole("button", { name: "Save" });
    expect(save[0]).toBeDisabled();
    fireEvent.change(screen.getByLabelText("New close date for Gringotts - Beacon"), { target: { value: "2026-12-15" } });
    expect(save[0]).toBeEnabled();
    expect(screen.getAllByRole("button", { name: "Clear it" })).toHaveLength(1); // only the passed date
    fireEvent.click(screen.getByRole("button", { name: "Not this week" }));
    expect(onSnooze).toHaveBeenCalledOnce();
  });

  it("only lists them when an admin opens a teammate's day", () => {
    show([deal({})], false);
    expect(screen.getByRole("link", { name: "Gringotts - Beacon" })).toHaveAttribute("href", "/deals/d1");
    expect(screen.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Not this week" })).not.toBeInTheDocument();
  });
});
