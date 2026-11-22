import { describe, expect, it } from "vitest";

import { setViewerZone } from "../review/utcTime";
import { whenText } from "./whenText";

describe("whenText", () => {
  it("shows a stored UTC time as IST with the zone named, and leaves a plain day alone", () => {
    setViewerZone("Asia/Kolkata");
    expect(whenText("2026-11-23T11:00:00")).toMatch(/4:30\s?pm IST$/i); // 11:00 UTC = 4:30 pm IST
    expect(whenText("2026-11-23")).not.toMatch(/IST/);
    setViewerZone(null);
  });
});
