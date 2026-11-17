import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { PlanTileConfig } from "@/shared/api/generated/model";
import { TileForm } from "./TileForms";

const change = vi.fn();
vi.mock("@/shared/api/generated/marketing-control-panel/marketing-control-panel", () => ({
  useControlAddTile: () => ({ isPending: false, mutate: vi.fn() }),
  useControlChangeTile: () => ({ isPending: false, mutate: change }),
  useControlEnterTileValue: () => ({ isPending: false, mutate: vi.fn() }),
}));

const KINDS = { manual: "x", metric: "x", crm_record: "x" };
const READERS = { tier1_approved: "Tier 1 accounts approved", event_spend: "One event: spend" };
const tile = { id: "t1", label: "AI answers", source_kind: "metric", source_ref: "beacontrack_prompts_mentioned", target: 600, context: null, window_days: 30 } as unknown as PlanTileConfig;

function draw() {
  return render(<QueryClientProvider client={new QueryClient()}><TileForm motionKey="be-found" tile={tile} kinds={KINDS} readers={READERS} eventReaders={["event_spend"]} events={[{ id: "e1", name: "London", starts: null }]} onClose={() => undefined} /></QueryClientProvider>);
}

describe("the tile form when the source kind changes", () => {
  it("starts CRM records with no reader selected, not the old metric key, and refuses to save without one", () => {
    draw();
    fireEvent.change(screen.getByLabelText("Where the number comes from"), { target: { value: "crm_record" } });
    expect((screen.getByLabelText("What it counts") as HTMLSelectElement).value).toBe("");
    fireEvent.click(screen.getByRole("button", { name: "Save tile" }));
    expect(screen.getByRole("alert").textContent).toBe("Pick what it counts.");
    expect(change).not.toHaveBeenCalled();
  });

  it("asks for the event when an event reader is picked, and then saves reader:event", () => {
    draw();
    fireEvent.change(screen.getByLabelText("Where the number comes from"), { target: { value: "crm_record" } });
    fireEvent.change(screen.getByLabelText("What it counts"), { target: { value: "event_spend" } });
    fireEvent.click(screen.getByRole("button", { name: "Save tile" }));
    expect(screen.getByRole("alert").textContent).toBe("Pick the event it counts.");
    fireEvent.change(screen.getByLabelText("Which event"), { target: { value: "e1" } });
    fireEvent.click(screen.getByRole("button", { name: "Save tile" }));
    expect(change).toHaveBeenCalledWith(expect.objectContaining({ data: expect.objectContaining({ source_kind: "crm_record", source_ref: "event_spend:e1" }) }), expect.anything());
  });

  it("keeps the saved key when the kind is changed back to the tile's own", () => {
    draw();
    fireEvent.change(screen.getByLabelText("Where the number comes from"), { target: { value: "crm_record" } });
    fireEvent.change(screen.getByLabelText("Where the number comes from"), { target: { value: "metric" } });
    expect((screen.getByLabelText("Source detail") as HTMLInputElement).value).toBe("beacontrack_prompts_mentioned");
  });
});
