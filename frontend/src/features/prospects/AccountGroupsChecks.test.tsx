import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { ProspectListItem } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { AccountGroups } from "./AccountGroups";

vi.mock("@/shared/api/generated/timeline/timeline", () => ({ useGetCampaignTimelineSummaries: () => ({ data: undefined }) }));

const person = (id: string, name: string, account: { id: string; name: string } | null) => ({ id, name, title: "VP", account, buying_role: null, campaign: null, call_disposition: null, last_touch_at: null, calls: 0 }) as unknown as ProspectListItem;
const rows = [person("p1", "Ann", { id: "a1", name: "Acme" }), person("p2", "Bob", { id: "a1", name: "Acme" }), person("p3", "Cy", { id: "a2", name: "Beta" })];

function show(selected: string[]) {
  const onChange = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <MemoryRouter>
          <AccountGroups rows={rows} options={undefined} now={new Date()} linkState={{}} selection={{ selected: new Set(selected), onChange }} />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
  return onChange;
}

describe("AccountGroups checkboxes", () => {
  it("one box per person, and one on each account that ticks everyone there", async () => {
    const onChange = show(["p3"]);
    await userEvent.click(screen.getByRole("checkbox", { name: "Select everyone at Acme" }));
    expect([...onChange.mock.calls[0][0]].sort()).toEqual(["p1", "p2", "p3"]);
    await userEvent.click(screen.getByRole("checkbox", { name: "Select Bob" }));
    expect([...onChange.mock.calls[1][0]].sort()).toEqual(["p2", "p3"]);
  });

  it("an account whose people are all ticked shows ticked, and unticking clears just them", async () => {
    const onChange = show(["p1", "p2", "p3"]);
    expect(screen.getByRole("checkbox", { name: "Select everyone at Acme" })).toBeChecked();
    await userEvent.click(screen.getByRole("checkbox", { name: "Select everyone at Acme" }));
    expect([...onChange.mock.calls[0][0]]).toEqual(["p3"]);
  });
});
