import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AttributionTable, NOT_TRACKED_NOTE } from "./AttributionTable";

const state = vi.hoisted(() => ({ query: {} as Record<string, unknown>, calls: [] as unknown[] }));
vi.mock("@/shared/api/generated/marketing/marketing", () => ({
  useGetMarketingAttribution: (params: unknown) => {
    state.calls.push(params);
    return state.query;
  },
}));

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AttributionTable days={30} />
    </QueryClientProvider>,
  );
}

const row = (value: string, label: string, leads: number) => ({ value, label, leads, assigned: 1, first_touch: 1, demos: 1, meetings: 2, converted: 1, ttft_median_hours: 3, ttft_p90_hours: 50 });

describe("AttributionTable", () => {
  beforeEach(() => {
    state.calls = [];
  });

  it("lists each UTM value with its funnel counts, by source to start", () => {
    state.query = { isLoading: false, isError: false, data: { rows: [row("linkedin", "LinkedIn", 4), row("", "Not tracked", 2)] } };
    show();
    expect(screen.getByText("LinkedIn")).toBeInTheDocument();
    expect(screen.getByText("Not tracked")).toBeInTheDocument();
    expect(screen.getByText("4")).toBeInTheDocument();
    expect(screen.queryByText(NOT_TRACKED_NOTE)).not.toBeInTheDocument();
    expect(state.calls[0]).toEqual({ days: 30, by: "source" });
  });

  it("asks for the other grouping when one is picked", () => {
    state.query = { isLoading: false, isError: false, data: { rows: [row("q4", "q4", 3)] } };
    show();
    fireEvent.click(screen.getByRole("radio", { name: "Campaign" }));
    expect(state.calls[state.calls.length - 1]).toEqual({ days: 30, by: "campaign" });
    expect(screen.getByText("Campaign", { selector: "th" })).toBeInTheDocument();
  });

  it("groups by asset and shows meetings and time to first touch", () => {
    state.query = { isLoading: false, isError: false, data: { rows: [row("a1", "The Big Book", 4), { ...row("", "Not tracked", 1), ttft_median_hours: null, ttft_p90_hours: null }] } };
    show();
    fireEvent.click(screen.getByRole("radio", { name: "Asset" }));
    expect(state.calls[state.calls.length - 1]).toEqual({ days: 30, by: "asset" });
    expect(screen.getByText("Asset", { selector: "th" })).toBeInTheDocument();
    expect(screen.getByText("Meetings", { selector: "th" })).toBeInTheDocument();
    expect(screen.getByText("3 h · p90 2.1 days")).toBeInTheDocument();
  });

  it("says nothing is tracked yet when every lead is in the Not tracked row", () => {
    state.query = { isLoading: false, isError: false, data: { rows: [row("", "Not tracked", 5)] } };
    show();
    expect(screen.getByText(NOT_TRACKED_NOTE)).toBeInTheDocument();
  });

  it("says so, not nothing, when it fails to load", () => {
    state.query = { isLoading: false, isError: true, data: undefined, refetch: () => undefined };
    show();
    expect(screen.getByRole("alert")).toHaveTextContent("Couldn't load lead attribution");
  });
});
