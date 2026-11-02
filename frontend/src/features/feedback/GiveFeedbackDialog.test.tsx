import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { sendFeedback } from "@/shared/api/generated/feedback/feedback";
import { GiveFeedbackDialog } from "./GiveFeedbackDialog";

vi.mock("@/shared/api/generated/feedback/feedback", () => ({ sendFeedback: vi.fn(async () => ({ id: "f1" })) }));

class FakeRecorder {
  static isTypeSupported = () => true;
  state = "inactive";
  mimeType = "audio/webm";
  ondataavailable: ((event: { data: Blob }) => void) | null = null;
  onstop: (() => void) | null = null;
  start() {
    this.state = "recording";
  }
  stop() {
    this.state = "inactive";
    this.ondataavailable?.({ data: new Blob(["sound"]) });
    this.onstop?.();
  }
}

const getUserMedia = vi.fn();
const track = { stop: vi.fn() };
const show = (onClose = vi.fn()) => {
  render(
    <MemoryRouter initialEntries={["/deals/d1?tab=notes"]}>
      <GiveFeedbackDialog open onClose={onClose} />
    </MemoryRouter>,
  );
  return onClose;
};
const send = () => screen.getByRole("button", { name: "Send" });

describe("GiveFeedbackDialog", () => {
  beforeEach(() => {
    vi.mocked(sendFeedback).mockClear();
    track.stop.mockClear();
    getUserMedia.mockReset().mockResolvedValue({ getTracks: () => [track] });
    vi.stubGlobal("MediaRecorder", FakeRecorder);
    Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: { getUserMedia } });
    URL.createObjectURL = vi.fn(() => "blob:take");
    URL.revokeObjectURL = vi.fn();
  });

  afterEach(() => vi.unstubAllGlobals());

  it("can't send until there's something to send, then sends the words and the page", async () => {
    const onClose = show();
    expect(send()).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Your feedback"), "  The filter forgets  ");
    await userEvent.click(send());
    await waitFor(() => expect(sendFeedback).toHaveBeenCalledWith({ page: "/deals/d1?tab=notes", text: "The filter forgets", audio: undefined }));
    expect(onClose).toHaveBeenCalled();
  });

  it("says which page goes with it", () => {
    show();
    expect(screen.getByText(/this page go with it: \/deals\/d1\?tab=notes/)).toBeInTheDocument();
  });

  it("records, stops, plays it back, records again, and sends the recording", async () => {
    show();
    await userEvent.click(screen.getByRole("button", { name: "Record a voice note" }));
    expect(screen.getByRole("status")).toHaveTextContent("Recording 0:00");
    expect(send()).toBeDisabled();

    await userEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(track.stop).toHaveBeenCalled();
    expect(screen.getByLabelText("Your voice note")).toHaveAttribute("src", "blob:take");

    await userEvent.click(screen.getByRole("button", { name: "Record again" }));
    expect(getUserMedia).toHaveBeenCalledTimes(2);
    await userEvent.click(screen.getByRole("button", { name: "Stop" }));

    await userEvent.click(send());
    await waitFor(() => expect(sendFeedback).toHaveBeenCalled());
    const [body] = vi.mocked(sendFeedback).mock.calls[0];
    expect(body.text).toBeUndefined();
    expect(body.audio).toBeInstanceOf(Blob);
  });

  it("falls back to typing when the microphone is refused", async () => {
    getUserMedia.mockRejectedValue(new DOMException("no", "NotAllowedError"));
    show();
    await userEvent.click(screen.getByRole("button", { name: "Record a voice note" }));
    expect(await screen.findByText(/Microphone access was denied. You can type it instead./)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Your feedback"), "Typed instead");
    expect(send()).toBeEnabled();
  });

  it("falls back to typing when the browser can't record at all", async () => {
    vi.stubGlobal("MediaRecorder", undefined);
    show();
    await userEvent.click(screen.getByRole("button", { name: "Record a voice note" }));
    expect(await screen.findByText(/This browser can't record. You can type it instead./)).toBeInTheDocument();
    expect(track.stop).toHaveBeenCalled();
  });

  it("keeps what's written when closing by accident, and stops a recording rather than leaving the microphone open", async () => {
    const onClose = show();
    await userEvent.type(screen.getByLabelText("Your feedback"), "Half a thought");
    await userEvent.click(screen.getByRole("button", { name: "Record a voice note" }));
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(track.stop).toHaveBeenCalled());
    expect(onClose).toHaveBeenCalled();
    expect(screen.getByLabelText("Your feedback")).toHaveValue("Half a thought");
  });

  it("keeps everything when sending fails", async () => {
    vi.mocked(sendFeedback).mockRejectedValueOnce(new Error("down"));
    const onClose = show();
    await userEvent.type(screen.getByLabelText("Your feedback"), "Important");
    await userEvent.click(send());
    await waitFor(() => expect(send()).toBeEnabled());
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Your feedback")).toHaveValue("Important");
  });
});
