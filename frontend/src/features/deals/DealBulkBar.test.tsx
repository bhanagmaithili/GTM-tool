import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DealCard, DealOptions } from "@/shared/api/generated/model";
import { updateDeals } from "@/shared/api/legacy";
import { toast, TooltipProvider } from "@/shared/ui";
import { DealBulkBar } from "./DealBulkBar";

vi.mock("@/shared/api/legacy", () => ({ updateDeals: vi.fn().mockResolvedValue({ updated: 2 }) }));

const deal = (id: string) => ({ id, name: `Deal ${id}`, stage: "commercial_negotiation" }) as unknown as DealCard;
const options = {
  stages: [
    { id: "poc_wip", label: "POC WIP", color: "teal", group: "active" },
    { id: "closed_won", label: "Closed Won", color: "green", group: "closed" },
  ],
  stage_rules: [{ value: "closed_won", label: "Closed Won", flags: { requires_first_year_acv: true } }],
  close_reasons: [],
} as unknown as DealOptions;

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <DealBulkBar selected={[deal("a"), deal("b")]} options={options} team={[]} onClear={() => undefined} />
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

async function moveTo(label: string) {
  await userEvent.click(screen.getByRole("button", { name: /Move to/ }));
  await userEvent.click(await screen.findByRole("menuitem", { name: label }));
}

describe("DealBulkBar", () => {
  beforeEach(() => vi.clearAllMocks());

  it("moves the selection to an ordinary stage in one go", async () => {
    show();
    await moveTo("POC WIP");
    await waitFor(() => expect(updateDeals).toHaveBeenCalledWith({ stage: "poc_wip", deal_ids: ["a", "b"] }));
  });

  it("won't close many deals at once when each needs its own first-year ACV", async () => {
    const warn = vi.spyOn(toast, "error");
    show();
    await moveTo("Closed Won");
    expect(updateDeals).not.toHaveBeenCalled();
    expect(warn).toHaveBeenCalledWith(expect.stringContaining("first-year ACV"), expect.anything());
  });
});
