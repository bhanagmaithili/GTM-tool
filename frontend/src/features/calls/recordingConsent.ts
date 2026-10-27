/**
 * The one-time recording notice, remembered per browser. The mic never starts,
 * by hand or on the countdown, until the rep has acknowledged it, and each
 * upload carries the time they did. The key is the classic app's, so reps who
 * acknowledged it there aren't asked again.
 */
const STORAGE_KEY = "crm.callRecording.consentAcknowledgedAt";

// Browsers that refuse storage keep the acknowledgement for this page session.
let inMemory: string | null = null;

export function recordingConsent(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY) ?? inMemory;
  } catch {
    return inMemory;
  }
}

export function acknowledgeRecording(now: Date = new Date()): string {
  inMemory = now.toISOString();
  try {
    window.localStorage.setItem(STORAGE_KEY, inMemory);
  } catch {
    // The in-memory copy covers this session.
  }
  return inMemory;
}

export function forgetRecordingConsent() {
  inMemory = null;
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    // ignore
  }
}
