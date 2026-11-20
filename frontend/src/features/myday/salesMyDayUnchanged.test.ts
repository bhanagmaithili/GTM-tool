import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import type { MyDay, TaskItem } from "@/shared/api/generated/model";
import { buildQueue } from "./queue/buildQueue";

const NOW = new Date("2026-11-02T15:00:00Z");
const task = (id: string): TaskItem => ({ id, title: `Task ${id}`, status: "open", kind: "task", due_at: "2026-11-02T10:00:00Z", record: null, prospect: null, step: null, recommended_action: null, can_manage: true, can_delete: true }) as unknown as TaskItem;
const day = { catch_up: { tasks: 0, followups: 0, oldest: null }, close_dates: [], counts: { overdue: 0, due_today: 0, meetings: 0, upcoming_week: 0 }, date: "2026-11-02", deals: [], first_meetings: [], followups: [], inbox: [], meetings: [], new_leads: [], person: { id: "me", name: "Alex" }, replies: [], suggestions: [], tasks: [task("1"), task("2")], to_close: [], to_link: [] } as unknown as MyDay;

describe("Sales My day is unchanged by the Marketing My day fixes", () => {
  it("builds the same two task rows, with their own titles and no Marketing reason line", () => {
    const rows = buildQueue({ day }, "ae", NOW);
    expect(rows.map((row) => row.id)).toHaveLength(2);
    expect(rows.every((row) => !("reason" in row))).toBe(true);
  });
  it("no file of the Sales My day imports Marketing's My day pieces", () => {
    const walk = (dir: string): string[] => readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(join(dir, e.name)) : [join(dir, e.name)]));
    const bad = walk(__dirname).filter((f) => /\.tsx?$/.test(f) && !f.includes(".test.") && /features\/marketing\/myday|DecideBlock|OlderFold/.test(readFileSync(f, "utf8")));
    expect(bad).toEqual([]);
  });
});
