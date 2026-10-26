import { afterEach, expect, it, vi } from "vitest";

import {
  acknowledgeRecordingConsent,
  getRecordingConsent,
  hasRecordingConsent,
  resetRecordingConsentForTests,
} from "./callRecordingConsent";

afterEach(() => {
  vi.restoreAllMocks();
  resetRecordingConsentForTests();
});

it("has no consent until the rep acknowledges the notice", () => {
  expect(hasRecordingConsent()).toBe(false);
  expect(getRecordingConsent()).toBeNull();
});

it("remembers the acknowledgement time, not the time of each upload", () => {
  const iso = acknowledgeRecordingConsent(new Date("2026-10-20T09:30:00.000Z"));
  expect(iso).toBe("2026-10-20T09:30:00.000Z");
  expect(getRecordingConsent()).toBe("2026-10-20T09:30:00.000Z");
  expect(localStorage.getItem("crm.callRecording.consentAcknowledgedAt")).toBe(iso);
});

it("still works for the session when storage is blocked", () => {
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  acknowledgeRecordingConsent(new Date("2026-10-21T00:00:00.000Z"));
  expect(getRecordingConsent()).toBe("2026-10-21T00:00:00.000Z");
});
