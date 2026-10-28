import { describe, expect, it } from "vitest";

import { columnTotals, compareRows } from "./comparison";

const classic = [
  { rep_name: "Jacob", calls: 80 },
  { rep_name: "Pravalika  Jamalpur", calls: 10 },
  { rep_name: "Left Team", calls: 4 },
];
const rebuilt = [
  { name: "jacob", calls: 92 },
  { name: "Pravalika Jamalpur", calls: 10 },
  { name: "New Rep", calls: 3 },
];

describe("compareRows", () => {
  const rows = compareRows(classic, rebuilt, { classic: (r) => r.rep_name, rebuilt: (r) => r.name }, [{ label: "Calls", classic: (r) => r.calls, rebuilt: (r) => r.calls }]);

  it("matches reps by name, ignoring case and spacing, and keeps the rebuilt order", () => {
    expect(rows.map((row) => row.name)).toEqual(["jacob", "Pravalika Jamalpur", "New Rep", "Left Team"]);
    expect(rows[0].values[0]).toEqual({ classic: 80, rebuilt: 92 });
  });

  it("leaves a side empty for a rep it doesn't list", () => {
    expect(rows[2].values[0]).toEqual({ classic: null, rebuilt: 3 });
    expect(rows[3].values[0]).toEqual({ classic: 4, rebuilt: null });
  });

  it("totals each side", () => {
    expect(columnTotals(rows, 1)).toEqual([{ classic: 94, rebuilt: 105 }]);
    expect(columnTotals([], 1)).toEqual([{ classic: null, rebuilt: null }]);
  });
});
