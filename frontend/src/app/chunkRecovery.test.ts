import { describe, expect, it, vi } from "vitest";
import { installChunkRecovery, isStaleChunkError, staleChunkReload } from "./chunkRecovery";

describe("chunk recovery", () => {
  it("reloads once and keeps the guard across load and a second document", () => {
    const values = new Map<string, string>();
    const storage = { getItem: (key: string) => values.get(key) ?? null, setItem: (key: string, value: string) => { values.set(key, value); } };
    const reload = vi.fn();
    const first = new EventTarget();
    installChunkRecovery(first, storage, reload, () => 100_000);
    const failure = new Event("vite:preloadError", { cancelable: true });
    first.dispatchEvent(failure);
    expect(failure.defaultPrevented).toBe(true);
    first.dispatchEvent(new Event("load"));
    first.dispatchEvent(new Event("vite:preloadError"));
    const second = new EventTarget();
    installChunkRecovery(second, storage, reload, () => 100_001);
    second.dispatchEvent(new Event("load"));
    const persistentFailure = new Event("vite:preloadError", { cancelable: true });
    second.dispatchEvent(persistentFailure);
    expect(persistentFailure.defaultPrevented).toBe(false);
    expect(reload).toHaveBeenCalledTimes(1);
    const later = new EventTarget();
    installChunkRecovery(later, storage, reload, () => 200_000);
    later.dispatchEvent(new Event("vite:preloadError"));
    expect(reload).toHaveBeenCalledTimes(2);
  });

  it("does not crash or reload when storage is unavailable", () => {
    const target = new EventTarget();
    const reload = vi.fn();
    installChunkRecovery(target, { getItem: () => { throw new Error("Storage blocked"); }, setItem: vi.fn() }, reload);
    expect(() => target.dispatchEvent(new Event("vite:preloadError"))).not.toThrow();
    expect(reload).not.toHaveBeenCalled();
  });

  it("tells a page file a deploy replaced from any other error, in each browser's words", () => {
    expect(isStaleChunkError(new TypeError("Failed to fetch dynamically imported module: https://crm/assets/MeetingsPage-abc.js"))).toBe(true);
    expect(isStaleChunkError(new TypeError("Importing a module script failed."))).toBe(true);
    expect(isStaleChunkError(new Error("error loading dynamically imported module"))).toBe(true);
    expect(isStaleChunkError(new Error("Cannot read properties of undefined (reading 'label')"))).toBe(false);
    // A lazy page whose old chunk no longer exists after a deploy: React finds no default export.
    expect(isStaleChunkError(new TypeError("Cannot read properties of undefined (reading 'default')"))).toBe(true);
  });

  it("reloads once, counts a reload just started as under way, and gives up on a file that's still missing", () => {
    const values = new Map<string, string>();
    const storage = { getItem: (key: string) => values.get(key) ?? null, setItem: (key: string, value: string) => { values.set(key, value); } };
    const reload = vi.fn();
    expect(staleChunkReload(storage, reload, 100_000)).toBe("reloading");
    expect(staleChunkReload(storage, reload, 102_000)).toBe("reloading");
    expect(staleChunkReload(storage, reload, 120_000)).toBe("failed");
    expect(reload).toHaveBeenCalledTimes(1);
    expect(staleChunkReload(storage, reload, 200_000)).toBe("reloading");
    expect(reload).toHaveBeenCalledTimes(2);
  });
});
