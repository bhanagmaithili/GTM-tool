import { describe, expect, it } from "vitest";

import type { LibraryItem } from "@/shared/api/generated/model";
import { ALL, counts, DEFAULT_VIEW, forStage, inTab, refine, sortItems, type Labels } from "./filters";

const item = (over: Partial<LibraryItem>): LibraryItem => ({
  id: over.title ?? "x",
  title: "Item",
  url: "https://docs.google.com/presentation/d/1Deck12345678/edit",
  preview_url: null,
  kind: "slides",
  thumbnail_url: null,
  category: "decks",
  description: null,
  stages: [],
  tags: [],
  internal: false,
  pinned: false,
  scope: "sales",
  motion: null,
  from_drive: false,
  uses: 0,
  last_used_at: null,
  created_by: null,
  created_at: "2026-10-01T10:00:00Z",
  updated_at: "2026-10-01T10:00:00Z",
  ...over,
});

const labels: Labels = {
  category: (v) => ({ decks: "Decks", documentation: "Knowledge pool" })[v] ?? v,
  stage: (id) => ({ poc_wip: "POC WIP", demo_done: "DEMO DONE" })[id] ?? id,
};

const deck = item({ title: "Build vs Buy", tags: ["Rocketlane"], stages: ["poc_wip"], uses: 3, created_at: "2026-10-03T10:00:00Z" });
const battlecard = item({ title: "Beacon vs Rocketlane", category: "documentation", kind: "doc", internal: true, stages: ["demo_done"], created_at: "2026-10-05T10:00:00Z" });
const pinned = item({ title: "Pitch deck", pinned: true, created_at: "2026-09-01T10:00:00Z" });
const all = [deck, battlecard, pinned];

describe("refine", () => {
  it("matches every word across title, tags, category, stages and kind", () => {
    expect(refine(all, { ...DEFAULT_VIEW, q: "rocketlane" }, labels).map((i) => i.title)).toEqual(["Build vs Buy", "Beacon vs Rocketlane"]);
    expect(refine(all, { ...DEFAULT_VIEW, q: "rocketlane knowledge" }, labels).map((i) => i.title)).toEqual(["Beacon vs Rocketlane"]);
    expect(refine(all, { ...DEFAULT_VIEW, q: "poc wip slides" }, labels).map((i) => i.title)).toEqual(["Build vs Buy"]);
  });

  it("narrows by any of the chosen stages and by who it can go to", () => {
    expect(refine(all, { ...DEFAULT_VIEW, stages: ["poc_wip", "demo_done"] }, labels)).toHaveLength(2);
    expect(refine(all, { ...DEFAULT_VIEW, audience: "internal" }, labels).map((i) => i.title)).toEqual(["Beacon vs Rocketlane"]);
    expect(refine(all, { ...DEFAULT_VIEW, audience: "shareable" }, labels)).toHaveLength(2);
  });
});

describe("tabs and order", () => {
  it("counts each category and keeps All whole", () => {
    expect(counts(all)).toEqual({ [ALL]: 3, decks: 2, documentation: 1 });
    expect(inTab(all, "documentation")).toEqual([battlecard]);
    expect(inTab(all, ALL)).toEqual(all);
  });

  it("puts pinned items first, then the chosen order", () => {
    expect(sortItems(all, "recent").map((i) => i.title)).toEqual(["Pitch deck", "Beacon vs Rocketlane", "Build vs Buy"]);
    expect(sortItems(all, "popular").map((i) => i.title)).toEqual(["Pitch deck", "Build vs Buy", "Beacon vs Rocketlane"]);
    expect(sortItems(all, "az").map((i) => i.title)).toEqual(["Pitch deck", "Beacon vs Rocketlane", "Build vs Buy"]);
  });

  it("gives a deal only what's filed for its stage", () => {
    expect(forStage(all, "poc_wip")).toEqual([deck]);
    expect(forStage(all, null)).toEqual([]);
  });
});
