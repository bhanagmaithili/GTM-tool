const A_DAY_MS = 24 * 3_600_000;

/** The owner's been asked and has a day to answer before it can go again. An answer ends the wait. */
export function waitingOnAnswer(asked: string | null | undefined, answered: string | null | undefined, now: Date): boolean {
  return Boolean(asked && !answered && now.getTime() - new Date(asked).getTime() < A_DAY_MS);
}
