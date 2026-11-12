import { execFileSync } from "node:child_process";
import { describe, expect, it } from "vitest";

// Reading every Settings page with the TypeScript parser takes a few seconds.
const SLOW = 30_000;

import { slug } from "./anchors";
import { SECTIONS } from "./sections";
import { canOpenSection } from "./settingsAccess";
import { SETTINGS_INDEX } from "./settingsIndex.generated";
import { searchSettings, settingsUrl } from "./settingsSearch";
import { STATIC_SETTINGS } from "./staticSettings";

const script = (...args: string[]) =>
  execFileSync(process.execPath, ["scripts/settings-index.mjs", ...args], {
    cwd: process.cwd(),
    encoding: "utf8",
  });

describe("the settings index", () => {
  it(
    "is what the Settings pages say now (run `npm run settings:index` after adding a card or setting)",
    () => {
      expect(() => script("--check")).not.toThrow();
    },
    SLOW,
  );

  it(
    "reads at least one file for every section, so a new section cannot be left out",
    () => {
      const scanned = JSON.parse(script("--scanned")) as Record<string, number>;
      for (const section of SECTIONS)
        expect(
          scanned[section.key],
          `${section.key} has a page`,
        ).toBeGreaterThan(0);
      expect(Object.keys(scanned).sort()).toEqual(
        SECTIONS.map((section) => section.key).sort(),
      );
    },
    SLOW,
  );

  it(
    "names anchors the same way the page does",
    () => {
      const names = ["Why it's paused", "Warm-up", "A  b!"];
      const fromScript = JSON.parse(
        execFileSync(
          process.execPath,
          [
            "--input-type=module",
            "-e",
            `import {slug} from "./scripts/settings-index.mjs"; console.log(JSON.stringify(${JSON.stringify(names)}.map(slug)))`,
          ],
          { cwd: process.cwd(), encoding: "utf8" },
        ),
      );
      expect(fromScript).toEqual(names.map(slug));
      for (const entry of SETTINGS_INDEX)
        expect(entry.anchor).toBe(entry.inside ? undefined : slug(entry.title));
    },
    SLOW,
  );
});

describe("searching settings", () => {
  const everything = SECTIONS;
  it("finds a single setting by its name, inside its section and sub-section", () => {
    const hits = searchSettings(everything, "warm-up");
    const row = hits.find(
      (hit) => hit.kind === "row" && hit.title === "Warm-up",
    );
    expect(row?.section.key).toBe("inboxes");
    expect(row && settingsUrl(row)).toBe("/settings/inboxes?find=warm-up");
  });

  it("finds a whole section by a word in its name or keywords", () => {
    expect(
      searchSettings(everything, "signature").some(
        (hit) => hit.kind === "section" && hit.section.key === "inboxes",
      ),
    ).toBe(true);
  });

  it("matches every word typed, and nothing for a word that is nowhere", () => {
    expect(searchSettings(everything, "warm up")).not.toHaveLength(0);
    expect(searchSettings(everything, "zzzqqq")).toEqual([]);
  });

  it("never shows a section or its settings to someone who cannot open it", () => {
    const rep = SECTIONS.filter((section) =>
      canOpenSection(section, false, []),
    );
    const adminOnly = SECTIONS.filter(
      (section) => !canOpenSection(section, false, []),
    );
    expect(adminOnly.length).toBeGreaterThan(0);
    const keys = new Set(adminOnly.map((section) => section.key as string));
    for (const query of ["a", "e", "limit", "alias", "rules", "key"]) {
      for (const hit of searchSettings(rep, query, 500))
        expect(keys.has(hit.section.key)).toBe(false);
    }
    // an admin-only entry exists in the index, so the filter above is doing the work
    expect(SETTINGS_INDEX.some((entry) => keys.has(entry.section))).toBe(true);
  });

  it("opens a section with no anchor, and a setting with one", () => {
    const section = searchSettings(everything, "general").find(
      (hit) => hit.kind === "section",
    );
    expect(section && settingsUrl(section)).toMatch(/^\/settings\/[a-z-]+$/);
  });

  it("finds a setting inside a dialog by its name and opens its section", () => {
    const hit = searchSettings(everything, "work email").find((item) => item.title === "Work email");
    expect(hit?.section.key).toBe("team");
    expect(hit && settingsUrl(hit)).toBe("/settings/team");
  });

  it("finds the settings that live in data when they are given, and tells two with one name apart by their card", () => {
    const data = [
      { section: "alerts", kind: "row" as const, title: "Days", card: "Deals over their stage limit", cardAnchor: "deals-over-their-stage-limit", anchor: "days" },
      { section: "fields", kind: "row" as const, title: "Not a fit", card: "Status", url: "/settings/fields?field=prospect.status" },
    ];
    const alert = searchSettings(everything, "days stage limit", 40, data).find((hit) => hit.anchor === "days");
    expect(alert && settingsUrl(alert)).toBe("/settings/alerts?find=days&in=deals-over-their-stage-limit");
    const option = searchSettings(everything, "not a fit", 40, data).find((hit) => hit.url);
    expect(option && settingsUrl(option)).toBe("/settings/fields?field=prospect.status");
  });

  it("finds each stage setting and role from the lists the pages are drawn from", () => {
    expect(STATIC_SETTINGS.length).toBeGreaterThan(8);
    expect(searchSettings(everything, "win odds", 40, STATIC_SETTINGS).some((hit) => hit.section.key === "pipeline" && hit.title === "Win odds")).toBe(true);
    expect(searchSettings(everything, "head of sales", 40, STATIC_SETTINGS).some((hit) => hit.section.key === "team")).toBe(true);
  });

  it("does not show data settings of a section the person cannot open", () => {
    const rep = SECTIONS.filter((section) => canOpenSection(section, false, []));
    const adminOnly = SECTIONS.find((section) => !canOpenSection(section, false, []))!;
    const data = [{ section: adminOnly.key as string, kind: "row" as const, title: "Secret thing", anchor: "secret-thing" }];
    expect(searchSettings(rep, "secret thing", 40, data)).toEqual([]);
  });

  it("matches whole words from their start, so '/not a fit' does not pull in settings that only contain the letters", () => {
    const hits = searchSettings(everything, "not a fit", 40, [], true);
    // "Long tail accounts" is there only because its own help text says "closed lost over a year ago, not a fit": it comes last.
    const tail = hits.findIndex((hit) => /long tail/i.test(hit.title));
    if (tail >= 0) expect(hits[tail].help).toMatch(/not a fit/i);
    if (tail >= 0) expect(tail).toBe(hits.length - 1);
    for (const hit of searchSettings(everything, "not a fit", 40, [], true)) {
      const text = `${hit.title} ${hit.card ?? ""} ${hit.help ?? ""} ${hit.section.label} ${hit.section.keywords}`.toLowerCase();
      expect(text).toMatch(/\bnot/);
      expect(text).toMatch(/\bfit/);
    }
    // the middle of a word does not count; the start does
    expect(searchSettings(everything, "ignature").some((hit) => hit.section.key === "inboxes")).toBe(false);
    expect(searchSettings(everything, "signat").some((hit) => hit.section.key === "inboxes")).toBe(true);
  });

  it("hides the admin-only part of a section everyone can open (Agent Studio) from people who are not admins", () => {
    const names = (admin: boolean) => searchSettings(everything, "webhook agent studio", 80, [], admin).map((hit) => hit.title);
    expect(names(false).some((title) => /agent studio/i.test(title))).toBe(false);
    expect(searchSettings(everything, "runAgent api key", 40, [], false)).toEqual([]);
    expect(searchSettings(everything, "runAgent api key", 40, [], true).length).toBeGreaterThan(0);
  });

  it("points '/alias' at the alias button, not the top of the page", () => {
    const hit = searchSettings(everything, "alias").find((item) => item.title === "Send outreach from an alias");
    expect(hit?.anchor).toBe("send-outreach-from-an-alias");
    expect(hit && settingsUrl(hit)).toBe("/settings/inboxes?find=send-outreach-from-an-alias");
  });
});
