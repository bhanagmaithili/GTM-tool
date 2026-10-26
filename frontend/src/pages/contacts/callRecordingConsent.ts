/**
 * One-time call-recording notice, remembered per browser.
 *
 * The recorder used to stamp `consent_acknowledged_at = now` on every upload
 * with no consent step at all, and the call drawers auto-started the mic ten
 * seconds after opening. Now the rep acknowledges the notice once (before the
 * mic can start, auto or manual) and uploads send the time of that
 * acknowledgement — never a time nobody acknowledged anything.
 */

const STORAGE_KEY = "crm.callRecording.consentAcknowledgedAt";

// Fallback for browsers that refuse storage (private mode, blocked site
// data): the acknowledgement then lasts for this page session.
let inMemory: string | null = null;

export function getRecordingConsent(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY) ?? inMemory;
  } catch {
    return inMemory;
  }
}

export function hasRecordingConsent(): boolean {
  return getRecordingConsent() !== null;
}

/** Record the acknowledgement; returns its ISO timestamp. */
export function acknowledgeRecordingConsent(now: Date = new Date()): string {
  const iso = now.toISOString();
  inMemory = iso;
  try {
    window.localStorage.setItem(STORAGE_KEY, iso);
  } catch {
    // Storage unavailable — the in-memory copy covers this session.
  }
  return iso;
}

/** Test helper: forget the acknowledgement. */
export function resetRecordingConsentForTests() {
  inMemory = null;
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    // ignore
  }
}
