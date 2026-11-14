import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { describe, expect, it, vi } from "vitest";

import type { AccountSummary } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { AccountsToolbar } from "./AccountsToolbar";
import { blankListState, type AccountListState } from "./useAccountListState";

vi.mock("@/shared/api/generated/accounts/accounts", () => ({ useGetAccountSearchTerms: () => ({ data: undefined }) }));
vi.mock("@/features/marketing/useChannels", () => ({ useMarketingChannels: () => [] }));
vi.mock("@/features/tags/TagFilter", () => ({ TagFilter: () => null }));
vi.mock("@/features/people/DesignationFilter", () => ({ DesignationFilter: () => null }));
vi.mock("./IndustryFilter", () => ({ IndustryFilter: () => null }));

const show = (element: ReactElement) => render(element, { wrapper: ({ children }) => <TooltipProvider>{children}</TooltipProvider> });
const toolbar = (patch: Partial<AccountListState> = {}, summary?: Partial<AccountSummary>, update = vi.fn()) =>
  show(<AccountsToolbar state={{ ...blankListState(), ...patch }} update={update} reset={vi.fn()} hasFilters={false} options={undefined} summary={summary as AccountSummary} team={[]} marketing={false} />);

describe("AccountsToolbar", () => {
  it("shows what's on under More as a chip that clears it, and counts it", () => {
    const update = vi.fn();
    toolbar({ disposition: ["working"], journey: ["aware"] }, undefined, update);

    expect(screen.getByRole("button", { name: "More (2)" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Clear Disposition: 1" }));
    expect(update).toHaveBeenCalledWith({ disposition: [] });
    expect(screen.getByRole("button", { name: "Clear Journey: 1" })).toBeInTheDocument();
  });

  it("gives Channel, Source and the prospect range chips too", () => {
    toolbar({ channel: ["events"], origin: "marketing", pmin: "3" });

    expect(screen.getByRole("button", { name: "More (3)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Clear Channel: 1" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Clear Source: Marketing" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Clear Prospects: 3 to any" })).toBeInTheDocument();
  });

  it("doesn't count Thin's own range as a filter someone added", () => {
    toolbar({ view: "thin", pmax: "2" });

    expect(screen.getByRole("button", { name: "More" })).toBeInTheDocument();
  });

  it("hides Fit tier until tiers exist", () => {
    toolbar({}, { tier_a: 0, tier_b: 0 });
    expect(screen.queryByRole("button", { name: /Fit tier/ })).not.toBeInTheDocument();
  });

  it("shows Fit tier once a tier exists", () => {
    toolbar({}, { tier_a: 0, tier_b: 14 });
    expect(screen.getByRole("button", { name: /Fit tier/ })).toBeInTheDocument();
  });
});
