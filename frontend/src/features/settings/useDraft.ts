import { useCallback, useEffect, useRef, useState } from "react";

/**
 * A local copy of server settings to edit, saved in one go.
 * The copy follows the server while there are no unsaved changes, so a save
 * or a reload elsewhere shows up; with changes, the edits win until saved or discarded.
 */
export function useDraft<T>(source: T | undefined) {
  const [draft, setDraft] = useState<T | undefined>(source);
  const base = useRef<string>(JSON.stringify(source ?? null));
  const sourceKey = JSON.stringify(source ?? null);
  const draftKey = JSON.stringify(draft ?? null);
  const dirty = source !== undefined && draft !== undefined && draftKey !== base.current;

  useEffect(() => {
    if (sourceKey === base.current) return;
    const wasDirty = draftKey !== base.current;
    base.current = sourceKey;
    if (!wasDirty) setDraft(JSON.parse(sourceKey) as T);
    // Only a new server value should reset the copy, not every edit.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sourceKey]);

  const patch = useCallback((changes: Partial<T>) => setDraft((current) => (current === undefined ? current : { ...current, ...changes })), []);
  const discard = useCallback(() => setDraft(JSON.parse(base.current) as T), []);
  /** After a save, the saved value is the new baseline. */
  const commit = useCallback((saved: T) => {
    base.current = JSON.stringify(saved);
    setDraft(saved);
  }, []);
  return { draft, setDraft, patch, dirty, discard, commit };
}
