import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useVoiceNote } from "./useVoiceNote";

class FakeRecorder {
  static isTypeSupported = () => true;
  static sound: string[] = ["sound"];
  state = "inactive";
  mimeType = "audio/webm";
  ondataavailable: ((event: { data: Blob }) => void) | null = null;
  onstop: (() => void) | null = null;
  start() {
    this.state = "recording";
  }
  stop() {
    this.state = "inactive";
    FakeRecorder.sound.forEach((part) => this.ondataavailable?.({ data: new Blob([part]) }));
    this.onstop?.();
  }
}

const track = { stop: vi.fn() };

describe("useVoiceNote", () => {
  beforeEach(() => {
    track.stop.mockClear();
    FakeRecorder.sound = ["sound"];
    vi.stubGlobal("MediaRecorder", FakeRecorder);
    Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: { getUserMedia: vi.fn(async () => ({ getTracks: () => [track] })) } });
  });

  afterEach(() => vi.unstubAllGlobals());

  it("records, then hands over the note and closes the microphone", async () => {
    const { result } = renderHook(() => useVoiceNote());
    await act(() => result.current.start());
    expect(result.current.recording).toBe(true);

    await act(() => result.current.stop());

    expect(result.current.recording).toBe(false);
    expect(result.current.note?.size).toBeGreaterThan(0);
    expect(track.stop).toHaveBeenCalled();

    act(() => result.current.clear());
    expect(result.current.note).toBeNull();
  });

  it("says so when the microphone is refused", async () => {
    Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: { getUserMedia: vi.fn(async () => { throw new DOMException("no", "NotAllowedError"); }) } });
    const { result } = renderHook(() => useVoiceNote());

    await act(() => result.current.start());

    expect(result.current.recording).toBe(false);
    expect(result.current.error).toContain("denied");
  });

  it("gives no note when nothing was recorded", async () => {
    FakeRecorder.sound = [];
    const { result } = renderHook(() => useVoiceNote());
    await act(() => result.current.start());

    await act(() => result.current.stop());

    expect(result.current.note).toBeNull();
    expect(result.current.error).toContain("Nothing was recorded");
  });

  it("never leaves the microphone open behind a closed screen", async () => {
    const { result, unmount } = renderHook(() => useVoiceNote());
    await act(() => result.current.start());

    unmount();

    expect(track.stop).toHaveBeenCalled();
  });
});
