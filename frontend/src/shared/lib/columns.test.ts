import { describe, expect, it } from "vitest";

import { columnsFor, layoutOf, pickColumns, resolveColumns, type ColumnOption } from "./columns";

const OPTIONS: ColumnOption[] = [
  { id: "name", label: "Name", locked: true },
  { id: "status", label: "Status" },
  { id: "email", label: "Email" },
  { id: "events", label: "Events", defaultHidden: true },
];

const visibleIds = (layout: Parameters<typeof resolveColumns>[1]) =>
  resolveColumns(OPTIONS, layout)
    .filter((column) => column.visible)
    .map((column) => column.id);

describe("column layouts", () => {
  it("starts from the defaults", () => {
    expect(visibleIds(null)).toEqual(["name", "status", "email"]);
  });

  it("keeps a person's order and hidden columns, with the locked column first", () => {
    expect(visibleIds({ order: ["email", "name", "status", "events"], hidden: ["status"] })).toEqual(["name", "email", "events"]);
  });

  it("shows columns added after the layout was saved by their default", () => {
    const saved = { order: ["name", "status"], hidden: [] };
    expect(visibleIds(saved)).toEqual(["name", "status", "email"]);
    expect(resolveColumns(OPTIONS, saved).map((column) => column.id)).toEqual(["name", "status", "email", "events"]);
  });

  it("round-trips through a saved layout and picks definitions in order", () => {
    const columns = resolveColumns(OPTIONS, { order: ["name", "email", "status", "events"], hidden: ["events"] });
    expect(resolveColumns(OPTIONS, layoutOf(columns))).toEqual(columns);
    const picked = pickColumns([{ id: "status" }, { id: "email" }, { id: "name" }, { id: "gone" }], columns);
    expect(picked.map((definition) => definition.id)).toEqual(["name", "email", "status"]);
  });
});

describe("marketing's columns", () => {
  const options: ColumnOption[] = [{ id: "name_asc", label: "Account", locked: true }, { id: "channel", label: "Channel" }, { id: "ae", label: "AE" }];
  it("leaves Channel out of the Sales view and offers it everywhere else, as every view lists marketing's accounts", () => {
    expect(columnsFor(options, "sales").map((option) => option.id)).toEqual(["name_asc", "ae"]);
    for (const origin of ["", "marketing", "all"]) expect(columnsFor(options, origin).map((option) => option.id)).toContain("channel");
    expect(resolveColumns(columnsFor(options, "marketing"), null).find((c) => c.id === "channel")?.visible).toBe(true);
  });
});
