import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createRef } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CallRecordingPanel, type CallRecordingPanelHandle } from "./CallRecordingPanel";
import { acknowledgeRecordingConsent, resetRecordingConsentForTests } from "./callRecordingConsent";

const api = vi.hoisted(() => ({
  upload: vi.fn(),
  get: vi.fn(),
  listForContact: vi.fn(),
  listForDeal: vi.fn(),
  patch: vi.fn(),
  retry: vi.fn(),
  delete: vi.fn(),
}));
vi.mock("../../lib/api", () => ({ callRecordingsApi: api }));

class FakeRecorder {
  static isTypeSupported = () => true;
  state: "inactive" | "recording" | "paused" = "inactive";
  mimeType = "audio/webm";
  ondataavailable: ((event: { data: Blob }) => void) | null = null;
  onstop: (() => void) | null = null;
  onerror: (() => void) | null = null;
  start() { this.state = "recording"; }
  stop() {
    if (this.state === "inactive") return;
    this.state = "inactive";
    this.ondataavailable?.({ data: new Blob(["audio"], { type: "audio/webm" }) });
    this.onstop?.();
  }
  pause() { this.state = "paused"; }
  resume() { this.state = "recording"; }
}

class FakeAudioContext {
  state = "running";
  createMediaStreamSource() { return { connect() {} }; }
  createAnalyser() { return { fftSize: 1024, getFloatTimeDomainData() {} }; }
  close() { this.state = "closed"; return Promise.resolve(); }
}

const track = { stop: vi.fn() };
const getUserMedia = vi.fn();

beforeEach(() => {
  vi.stubGlobal("MediaRecorder", FakeRecorder);
  vi.stubGlobal("AudioContext", FakeAudioContext);
  getUserMedia.mockResolvedValue({ getTracks: () => [track] });
  Object.defineProperty(navigator, "mediaDevices", { value: { getUserMedia }, configurable: true });
  api.listForContact.mockResolvedValue([]);
  api.listForDeal.mockResolvedValue([]);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
  resetRecordingConsentForTests();
});

describe("CallRecordingPanel", () => {
  it("will not open the mic before the recording notice is acknowledged", async () => {
    const ref = createRef<CallRecordingPanelHandle>();
    render(<CallRecordingPanel ref={ref} contactId="c1" />);
    expect(screen.getByText("Before you record a call")).toBeInTheDocument();

    // The drawers' 10s auto-start calls this.
    act(() => { ref.current!.startRecording(); });
    expect(getUserMedia).not.toHaveBeenCalled();
    expect(screen.getByRole("status")).toHaveTextContent("confirm this notice first");

    fireEvent.click(screen.getByRole("button", { name: /I understand — start recording/ }));
    await waitFor(() => expect(getUserMedia).toHaveBeenCalledTimes(1));
  });

  it("uploads with the acknowledgement time and hands the id to a saving parent", async () => {
    acknowledgeRecordingConsent(new Date("2026-10-01T08:00:00.000Z"));
    api.upload.mockResolvedValue({ id: "rec-1", status: "uploaded", created_at: "2026-10-25T10:00:00Z" });
    const ref = createRef<CallRecordingPanelHandle>();
    const onBusyChange = vi.fn();
    render(<CallRecordingPanel ref={ref} contactId="c1" onBusyChange={onBusyChange} />);

    fireEvent.click(screen.getByRole("button", { name: /Start recording/ }));
    await screen.findByText("Recording");
    expect(onBusyChange).toHaveBeenLastCalledWith(true);

    let id: string | null = null;
    await act(async () => { id = await ref.current!.finishRecording(); });
    expect(id).toBe("rec-1");
    expect(api.upload).toHaveBeenCalledWith(expect.objectContaining({
      contactId: "c1",
      consentAcknowledgedAt: "2026-10-01T08:00:00.000Z",
    }));
    expect(onBusyChange).toHaveBeenLastCalledWith(false);
  });

  it("ignores an upload that finishes after the rep moved on", async () => {
    acknowledgeRecordingConsent();
    let resolveUpload!: (value: unknown) => void;
    api.upload.mockReturnValue(new Promise((resolve) => { resolveUpload = resolve; }));
    const ref = createRef<CallRecordingPanelHandle>();
    const onRecordingChange = vi.fn();
    const onSuggestion = vi.fn();
    const { unmount } = render(
      <CallRecordingPanel ref={ref} contactId="prospect-a" onRecordingChange={onRecordingChange} onSuggestion={onSuggestion} />,
    );
    fireEvent.click(screen.getByRole("button", { name: /Start recording/ }));
    await screen.findByText("Recording");

    const finishing = ref.current!.finishRecording();
    await waitFor(() => expect(api.upload).toHaveBeenCalled());
    unmount();
    await act(async () => {
      resolveUpload({ id: "rec-a", status: "uploaded", created_at: "2026-10-25T10:00:00Z" });
      await finishing;
    });

    // The next prospect's drawer must not receive A's recording or AI suggestion.
    expect(onRecordingChange).not.toHaveBeenCalledWith("rec-a");
    expect(api.get).not.toHaveBeenCalled();
    expect(onSuggestion).not.toHaveBeenCalled();
  });

  it("rejects finishRecording when the upload fails, so the parent keeps the drawer open", async () => {
    acknowledgeRecordingConsent();
    api.upload.mockRejectedValue(new Error("Recording upload failed (HTTP 500)"));
    const ref = createRef<CallRecordingPanelHandle>();
    render(<CallRecordingPanel ref={ref} contactId="c1" />);
    fireEvent.click(screen.getByRole("button", { name: /Start recording/ }));
    await screen.findByText("Recording");

    await act(async () => {
      await expect(ref.current!.finishRecording()).rejects.toThrow("HTTP 500");
    });
    expect(screen.getByText(/Recording upload failed/)).toBeInTheDocument();
  });
});
