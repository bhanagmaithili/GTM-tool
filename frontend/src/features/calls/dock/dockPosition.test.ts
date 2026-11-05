import { describe, expect, it } from "vitest";

import { clampSpot } from "./dockPosition";

const VIEW = { width: 1440, height: 900 };
const PANEL = { width: 378, height: 712 };

describe("clampSpot", () => {
  it("leaves a spot that fits where the rep put it", () => {
    expect(clampSpot({ x: 600, y: 40 }, PANEL, VIEW)).toEqual({ x: 600, y: 40 });
  });

  it("keeps the whole phone on screen when it's dragged past an edge", () => {
    expect(clampSpot({ x: -50, y: -20 }, PANEL, VIEW)).toEqual({ x: 8, y: 8 });
    expect(clampSpot({ x: 1400, y: 800 }, PANEL, VIEW)).toEqual({ x: 1440 - 378 - 8, y: 900 - 712 - 8 });
  });

  it("pulls a saved spot back in when the window is smaller than where it was left", () => {
    expect(clampSpot({ x: 1300, y: 600 }, { width: 192, height: 48 }, { width: 1024, height: 640 })).toEqual({ x: 1024 - 192 - 8, y: 640 - 48 - 8 });
    expect(clampSpot({ x: 1300, y: 600 }, PANEL, { width: 300, height: 500 })).toEqual({ x: 8, y: 8 });
  });
});
