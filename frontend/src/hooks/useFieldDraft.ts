import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Local text for an input that saves on blur, kept in step with the saved
 * value whenever the field is not being edited.
 *
 * Replaces uncontrolled `defaultValue` inputs: those keep whatever they
 * showed at mount, so after the value changed elsewhere (the at-a-glance
 * strip, a logged call setting the next step, a refetch) simply focusing
 * and leaving the field wrote the stale text back over the newer value.
 *
 * Call `begin` on focus and `end` on blur. A save that succeeds changes
 * `saved`, which re-syncs the draft; a failed one leaves the typed text in
 * place so the rep can retry.
 */
export function useFieldDraft(saved: string) {
  const [draft, setDraft] = useState(saved);
  const editingRef = useRef(false);

  useEffect(() => {
    if (!editingRef.current) setDraft(saved);
  }, [saved]);

  const begin = useCallback(() => {
    editingRef.current = true;
  }, []);

  const end = useCallback(() => {
    editingRef.current = false;
  }, []);

  /** Put the saved value back (a blur that changed nothing). */
  const reset = useCallback(() => setDraft(saved), [saved]);

  return { draft, setDraft, begin, end, reset };
}
