import { describe, expect, it } from "vitest";

import { createSerialQueue, meddpiccLevelPatch, meddpiccNotesPatch } from "./qualificationWrites";

describe("meddpiccLevelPatch", () => {
  it("changes one dimension on top of the latest scores and sends only meddpicc", () => {
    const latest = {
      meddpicc: { metrics: 2, champion: 1 },
      meddpicc_details: { metrics: { notes: "ROI agreed" } },
      close_reason: "price",
    };
    expect(meddpiccLevelPatch(latest, "champion", 3)).toEqual({ meddpicc: { metrics: 2, champion: 3 } });
  });

  it("sends nothing when the level is unchanged", () => {
    expect(meddpiccLevelPatch({ meddpicc: { metrics: 2 } }, "metrics", 2)).toBeNull();
    expect(meddpiccLevelPatch(null, "metrics", 0)).toBeNull();
  });
});

describe("meddpiccNotesPatch", () => {
  it("keeps the dimension's captured detail and the other dimensions' notes", () => {
    const latest = {
      meddpicc_details: {
        metrics: { notes: "old", summary: "AI summary", tags: ["roi"] },
        champion: { notes: "Priya" },
      },
    };
    expect(meddpiccNotesPatch(latest, "metrics", "  new evidence ", "2026-10-25T00:00:00.000Z")).toEqual({
      meddpicc_details: {
        metrics: { notes: "new evidence", summary: "AI summary", tags: ["roi"], updated_at: "2026-10-25T00:00:00.000Z" },
        champion: { notes: "Priya" },
      },
    });
  });

  it("clears notes with an explicit null, which the server's merge patch removes", () => {
    const patch = meddpiccNotesPatch(
      { meddpicc_details: { metrics: { notes: "old", summary: "AI summary" } } },
      "metrics",
      "   ",
      "2026-10-25T00:00:00.000Z",
    );
    expect(patch).toEqual({
      meddpicc_details: { metrics: { notes: null, summary: "AI summary", updated_at: "2026-10-25T00:00:00.000Z" } },
    });
    // JSON.stringify must keep the key; an undefined value would be dropped
    // and the stored notes would survive the merge.
    expect(JSON.stringify(patch)).toContain('"notes":null');
  });

  it("sends nothing on a blur without an edit", () => {
    expect(meddpiccNotesPatch({ meddpicc_details: { metrics: { notes: "same" } } }, "metrics", "same ")).toBeNull();
    expect(meddpiccNotesPatch({}, "metrics", "   ")).toBeNull();
  });
});

describe("createSerialQueue", () => {
  it("starts each task only after the previous one settled, even if it failed", async () => {
    const enqueue = createSerialQueue();
    const order: string[] = [];
    let releaseFirst!: () => void;
    const first = enqueue(() => new Promise<void>((resolve) => { releaseFirst = () => { order.push("first done"); resolve(); }; }));
    const second = enqueue(async () => { order.push("second start"); throw new Error("boom"); });
    const third = enqueue(async () => { order.push("third start"); return 3; });

    await Promise.resolve();
    expect(order).toEqual([]);
    releaseFirst();
    await first;
    await expect(second).rejects.toThrow("boom");
    await expect(third).resolves.toBe(3);
    expect(order).toEqual(["first done", "second start", "third start"]);
  });
});
