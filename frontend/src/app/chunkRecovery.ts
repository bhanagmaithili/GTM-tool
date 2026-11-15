const KEY = "beacon:stale-chunk-reload";
const RETRY_WINDOW_MS = 60_000;

// Keep the guard across page loads: window.load can fire before a lazy route
// fails, so clearing it there creates a reload loop for persistently missing assets.
export function installChunkRecovery(
  target: EventTarget,
  storage: Pick<Storage, "getItem" | "setItem">,
  reload: () => void,
  now: () => number = Date.now,
): () => void {
  let attempted = false;
  const recover = (event: Event) => {
    if (attempted) return;
    try {
      const previous = Number(storage.getItem(KEY));
      if (previous && now() - previous < RETRY_WINDOW_MS) return;
      storage.setItem(KEY, String(now()));
    } catch {
      // Without a persistent guard, leave the recoverable error UI in place.
      return;
    }
    attempted = true;
    event.preventDefault();
    reload();
  };
  target.addEventListener("vite:preloadError", recover);
  return () => target.removeEventListener("vite:preloadError", recover);
}

// A reload asked for this recently is still loading the new version, not a failure of it.
const IN_FLIGHT_MS = 5_000;

/** A page's code file is gone: a deploy replaced it while this tab was open (each browser words it differently). The last pattern is a lazy page whose old chunk was answered with something that isn't a module, so React finds no default export. */
export function isStaleChunkError(error: unknown): boolean {
  const text = error instanceof Error ? `${error.name} ${error.message}` : String(error);
  return /Failed to fetch dynamically imported module|Importing a module script failed|error loading dynamically imported module|ChunkLoadError|Unable to preload CSS|Cannot read propert(?:y|ies) of undefined \(reading 'default'\)/i.test(text);
}

/** The page's own reload, swappable in tests (jsdom can't spy on location.reload). */
export const page = { reload: () => window.location.reload() };

/**
 * Reload into the new version, once a minute at most, sharing the guard with installChunkRecovery: "reloading" when
 * a reload is under way (started here, or by the preload handler a moment ago), "failed" when one already ran and the
 * file is still missing, so the caller shows the error with its own Reload button instead.
 */
export function staleChunkReload(storage: Pick<Storage, "getItem" | "setItem">, reload: () => void, now: number = Date.now()): "reloading" | "failed" {
  try {
    const previous = Number(storage.getItem(KEY));
    if (previous && now - previous < RETRY_WINDOW_MS) return now - previous < IN_FLIGHT_MS ? "reloading" : "failed";
    storage.setItem(KEY, String(now));
  } catch {
    return "failed";
  }
  reload();
  return "reloading";
}
