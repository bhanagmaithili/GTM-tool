import { describe, expect, it } from "vitest";

import type { DealCard, DealOptions } from "@/shared/api/generated/model";
import { boardColumns } from "./stageOrder";

const options = { stages: [{ id: "p_identified", label: "Identified", color: "blue", group: "active" }] } as unknown as DealOptions;
const stray = { id: "1", stage: "demo_scheduled" } as unknown as DealCard;

describe("boardColumns", () => {
  it("flags a Sales stage on a Partnerships board as Needs a stage", () => {
    const columns = boardColumns(options, [stray], [], true);
    expect(columns.map((column) => column.label)).toEqual(["Identified", "Needs a stage: Demo scheduled"]);
    expect(columns[1].ghost).toBe(true);
  });

  it("leaves Sales' board as it was", () => {
    expect(boardColumns(options, [stray], []).map((column) => column.label)).toEqual(["Identified", "Demo scheduled"]);
  });
});
