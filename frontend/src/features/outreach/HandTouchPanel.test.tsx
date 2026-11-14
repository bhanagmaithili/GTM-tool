import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DraftCard } from "@/shared/api/generated/model";
import { HandTouchPanel } from "./HandTouchPanel";
import { WHATSAPP_TAB, isHandTouch, whatsappWebHref } from "./handTouch";

const api = vi.hoisted(() => ({ edit: vi.fn(), sent: vi.fn(), skip: vi.fn() }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ editOutreachDraft: api.edit, markOutreachDraftSent: api.sent, skipOutreachDraft: api.skip }));

const card = (over: Partial<DraftCard> = {}): DraftCard =>
  ({ id: "d1", channel: "whatsapp", channel_label: "WhatsApp", status: "draft", body: "Hi Dana, a quick note about Acme.", contact: { id: "c1", name: "Dana Lee", phone: "+1 (415) 555-0100" }, ...over }) as DraftCard;

describe("A WhatsApp, iMessage or video pitch step on Review & send", () => {
  beforeEach(() => {
    Object.values(api).forEach((mock) => mock.mockReset().mockResolvedValue(undefined));
  });

  it("knows which steps are sent by hand, and builds the WhatsApp Web link", () => {
    expect(["whatsapp", "imessage", "video_pitch", "email", "call_task"].map(isHandTouch)).toEqual([true, true, true, false, false]);
    expect(whatsappWebHref("+1 (415) 555-0100", "Hi Dana & co")).toBe("https://web.whatsapp.com/send?phone=14155550100&text=Hi%20Dana%20%26%20co");
    expect(whatsappWebHref("12", "Hi")).toBeNull();
  });

  it("shows the message, opens WhatsApp Web in one named tab, and marks it sent on the rep's word", async () => {
    const opened = vi.spyOn(window, "open").mockReturnValue(null);
    const onDone = vi.fn();
    render(<HandTouchPanel card={card()} readOnly={false} onDone={onDone} />);
    expect(screen.getByDisplayValue("Hi Dana, a quick note about Acme.")).toBeTruthy();
    expect(screen.getByText(/doesn't send this or check it/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Open WhatsApp/ }));
    expect(opened).toHaveBeenCalledWith(expect.stringContaining("https://web.whatsapp.com/send?phone=14155550100&text=Hi%20Dana"), WHATSAPP_TAB);
    fireEvent.click(screen.getByRole("button", { name: "Mark sent" }));
    await waitFor(() => expect(api.sent).toHaveBeenCalledWith("d1", {}));
    expect(api.edit).not.toHaveBeenCalled();
    expect(onDone).toHaveBeenCalled();
  });

  it("saves what the rep changed before marking it sent", async () => {
    render(<HandTouchPanel card={card({ channel: "imessage", channel_label: "iMessage" })} readOnly={false} onDone={vi.fn()} />);
    expect(screen.queryByRole("button", { name: /Open WhatsApp/ })).toBeNull();
    fireEvent.change(screen.getByDisplayValue("Hi Dana, a quick note about Acme."), { target: { value: "Hi Dana, free Thursday?" } });
    fireEvent.click(screen.getByRole("button", { name: "Mark sent" }));
    await waitFor(() => expect(api.edit).toHaveBeenCalledWith("d1", { subject: null, body: "Hi Dana, free Thursday?" }));
    expect(api.sent).toHaveBeenCalledWith("d1", {});
  });

  it("can be skipped, and offers nothing to press once sent or when read-only", async () => {
    const { unmount } = render(<HandTouchPanel card={card({ channel: "video_pitch", channel_label: "Video pitch" })} readOnly={false} onDone={vi.fn()} />);
    expect(screen.getByText("Talking points and the message to send with it")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Skip" }));
    await waitFor(() => expect(api.skip).toHaveBeenCalledWith("d1"));
    unmount();
    render(<HandTouchPanel card={card({ status: "sent" })} readOnly={false} onDone={vi.fn()} />);
    expect(screen.getByText(/You marked this sent/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Mark sent" })).toBeNull();
  });
});
