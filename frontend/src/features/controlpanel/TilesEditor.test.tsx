import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TilesEditor } from "./TilesEditor";

const state = vi.hoisted(() => ({ entered: [] as unknown[], added: [] as unknown[] }));
const tile = (o: object) => ({ id: "t1", label: "Branded searches", source_kind: "manual", source_ref: null, target: 500, context: null, window_days: null, sort_order: 1, value: 120, value_source: "GA4", value_as_of: "2026-11-15T00:00:00Z", can_enter: true, help: "A number typed in here.", ...o });
vi.mock("@/shared/api/generated/marketing-control-panel/marketing-control-panel", () => ({
  useControlTiles: () => ({ isPending: false, data: { items: [tile({}), tile({ id: "t2", label: "Search clicks", source_kind: "asset_metric", source_ref: "clicks", can_enter: false, value: 550, value_source: "Asset metrics uploads" })], kinds: { manual: "x", metric: "x", asset_metric: "x", ads_spend: "x" } } }),
  useControlDeleteTile: () => ({ isPending: false, mutate: vi.fn() }),
  useControlAddTile: () => ({ isPending: false, mutate: (v: unknown) => state.added.push(v) }),
  useControlChangeTile: () => ({ isPending: false, mutate: vi.fn() }),
  useControlEnterTileValue: () => ({ isPending: false, mutate: (v: unknown) => state.entered.push(v) }),
}));

const show = () => render(<QueryClientProvider client={new QueryClient()}><TilesEditor motionKey="be-found" onClose={vi.fn()} /></QueryClientProvider>);

describe("TilesEditor", () => {
  beforeEach(() => { state.entered = []; state.added = []; });

  it("lists each tile with its source and offers Enter number only where a number can be typed", () => {
    show();
    expect(screen.getByText("Branded searches")).toBeInTheDocument();
    expect(screen.getByText(/GA4, as of/)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Enter number" })).toHaveLength(1);
  });

  it("will not save a number without its source and sends the date it is true for", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Enter number" }));
    fireEvent.change(screen.getByLabelText("Source"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Number"), { target: { value: "130" } });
    fireEvent.click(screen.getByRole("button", { name: "Save number" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Say where the number came from.");
    expect(state.entered).toHaveLength(0);
    fireEvent.change(screen.getByLabelText("Source"), { target: { value: "GA4 key events" } });
    fireEvent.change(screen.getByLabelText("As of"), { target: { value: "2026-11-14" } });
    fireEvent.click(screen.getByRole("button", { name: "Save number" }));
    await waitFor(() => expect(state.entered).toHaveLength(1));
    expect(state.entered[0]).toMatchObject({ tileId: "t1", data: { value: "130", source: "GA4 key events", as_of: "2026-11-14T00:00:00Z" } });
  });

  it("adds a metric tile with its key", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Add tile" }));
    fireEvent.change(screen.getByLabelText("Label"), { target: { value: "Engaged accounts" } });
    fireEvent.change(screen.getByLabelText("Where the number comes from"), { target: { value: "metric" } });
    fireEvent.change(screen.getByLabelText("Source detail"), { target: { value: "recotap_engaged" } });
    fireEvent.click(screen.getByRole("button", { name: "Save tile" }));
    await waitFor(() => expect(state.added).toHaveLength(1));
    expect(state.added[0]).toMatchObject({ key: "be-found", data: { label: "Engaged accounts", source_kind: "metric", source_ref: "recotap_engaged", target: null } });
  });
});
