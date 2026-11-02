/** A title that could hold a required buying role. Titles only, no AI. */
export function isSenior(title: string | null | undefined): boolean {
  return /\b(vp|vice president|svp|evp|chief|c[a-z]o|head of|director)\b/i.test(title ?? "");
}
