/**
 * Use cases to save after the Qualified Lead stage-gate move. The picker is
 * pre-filled with the deal's use cases when the modal opens, so `picked` is
 * the rep's intended list; anything another user added to the deal while the
 * modal was open (in `current` but not `prefilled`) is kept as well. The old
 * gate sent only the picker's selection with an empty start, which replaced
 * whatever use cases the deal already had.
 */
export function mergeGateUseCases(picked: string[], current: string[], prefilled: string[]): string[] {
  const seen = new Set(prefilled);
  return Array.from(new Set([...picked, ...current.filter((option) => !seen.has(option))]));
}
