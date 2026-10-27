/**
 * The number to hand the phone's dialer: a leading "+" and digits only. Imported data sometimes fuses a
 * type letter into the number ("m+1 248-890-8149" for mobile); given to a tel: link, the dialer maps the
 * stray letter to a digit (m→6) and calls the wrong number.
 */
export function dialNumber(raw: string | null | undefined): string {
  const stripped = (raw ?? "").trim().replace(/^[^\d+]+/, "");
  const digits = stripped.replace(/[^\d]/g, "");
  return digits ? (stripped.startsWith("+") ? "+" : "") + digits : "";
}
