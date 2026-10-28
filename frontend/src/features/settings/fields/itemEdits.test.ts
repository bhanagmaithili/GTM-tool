import { describe, expect, it } from "vitest";

import { originOf, removeItem, renameItem, renamesFor } from "./itemEdits";

const saved = ["Q4 Lead Gen", "Webinar"];
const start = { items: [...saved], renamed: {} };

describe("a channel's options in Settings", () => {
  it("remembers which saved option a renamed one was", () => {
    const once = renameItem(start, 0, "Q4 Lead Ge", saved);
    const twice = renameItem(once, 0, "Q4 2026 Lead Gen", saved);
    expect(twice).toEqual({ items: ["Q4 2026 Lead Gen", "Webinar"], renamed: { "Q4 Lead Gen": "Q4 2026 Lead Gen" } });
    expect(originOf("Q4 2026 Lead Gen", saved, twice.renamed)).toBe("Q4 Lead Gen");
    // Typed back to the saved name: nothing to rename any more.
    expect(renameItem(twice, 0, "Q4 Lead Gen", saved).renamed).toEqual({});
  });

  it("treats a new option as new, even when it reuses a renamed option's old name", () => {
    const renamed = renameItem(start, 0, "Spring", saved);
    const added = { ...renamed, items: [...renamed.items, "Q4 Lead Gen"] };
    expect(originOf("Q4 Lead Gen", saved, added.renamed)).toBeNull();
    expect(renameItem(added, 2, "Q4 Lead Gen 2", saved).renamed).toEqual({ "Q4 Lead Gen": "Spring" });
  });

  it("drops the rename when the option is removed: records keep the old name", () => {
    const renamed = renameItem(start, 1, "Webinars", saved);
    expect(removeItem(renamed, 1, saved)).toEqual({ items: ["Q4 Lead Gen"], renamed: {} });
  });

  it("sends only renames to names still in the list", () => {
    const options = [
      { value: "linkedin_ads", label: "LinkedIn Ads", items: ["Q4 2026 Lead Gen", "Webinar"] },
      { value: "google_ads", label: "Google Ads", items: [] },
    ];
    const renamed = { linkedin_ads: { "Q4 Lead Gen": "Q4 2026 Lead Gen ", Webinar: "Webinar" }, google_ads: { Brand: "Brand 2" } };
    expect(renamesFor(options, renamed)).toEqual([{ value: "linkedin_ads", before: "Q4 Lead Gen", after: "Q4 2026 Lead Gen" }]);
  });
});
