import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/shared/api/http";
import { TooltipProvider } from "@/shared/ui";
import { useSendNow, type SendNowStep } from "./useSendNow";

const api = vi.hoisted(() => ({ sendNow: vi.fn(), approve: vi.fn(), done: vi.fn(), watchtower: undefined as unknown }));

vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: api.watchtower, isFetching: false, refetch: vi.fn() }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ sendOutreachStepNow: api.sendNow, approveOutreachDraft: api.approve }));

// A Tuesday: 11:40 pm in New York, 8:40 pm in Los Angeles.
const NOW = new Date("2026-11-04T04:40:00Z");
const JANE: SendNowStep = { id: "d1", channel: "email", name: "Jane", timezone: "America/New_York", scheduled_for: "2026-11-04T14:05:00Z" };

function Harness({ step, approve = false }: { step: SendNowStep; approve?: boolean }) {
  const sendNow = useSendNow(api.done);
  return (
    <TooltipProvider>
      <button type="button" onClick={() => sendNow.send(step, approve)}>
        Go
      </button>
      {sendNow.notice}
    </TooltipProvider>
  );
}

describe("Send now", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW);
    api.watchtower = undefined;
    api.sendNow.mockResolvedValue(undefined);
    api.approve.mockResolvedValue(undefined);
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("asks first when it's after hours there, and sends when they say so", async () => {
    render(<Harness step={JANE} />);
    fireEvent.click(screen.getByRole("button", { name: "Go" }));
    const asked = await screen.findByRole("dialog", { name: "Send now anyway?" });
    expect(asked).toHaveTextContent("It's 11:40 pm Tue for Jane (US Eastern). Send now anyway?");
    expect(api.sendNow).not.toHaveBeenCalled();
    fireEvent.click(within(asked).getByRole("button", { name: "Send now" }));
    await waitFor(() => expect(api.sendNow).toHaveBeenCalledWith("d1", { approve: false, after_hours_ok: true }));
    expect(api.done).toHaveBeenCalled();
  });

  it("keeps it for their time instead, and only approves when that's what was pressed", async () => {
    render(<Harness step={JANE} approve />);
    fireEvent.click(screen.getByRole("button", { name: "Go" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Keep for 9:05 am their time" }));
    await waitFor(() => expect(api.approve).toHaveBeenCalledWith("d1"));
    expect(api.sendNow).not.toHaveBeenCalled();
  });

  it("doesn't ask inside their hours, or for LinkedIn", async () => {
    render(<Harness step={{ ...JANE, timezone: "Asia/Kolkata" }} />);
    fireEvent.click(screen.getByRole("button", { name: "Go" }));
    await waitFor(() => expect(api.sendNow).toHaveBeenCalledWith("d1", { approve: false, after_hours_ok: false }));
  });

  it("asks when only the server knew it was late there", async () => {
    api.sendNow.mockRejectedValueOnce(new ApiError(422, "Invalid request", "It's after hours where they are. Confirm to send it now anyway."));
    render(<Harness step={{ ...JANE, timezone: null }} />);
    fireEvent.click(screen.getByRole("button", { name: "Go" }));
    expect(await screen.findByRole("dialog", { name: "Send now anyway?" })).toHaveTextContent("It's after hours for Jane.");
  });

  it("is stopped by an out-of-date Watchtower like any send", async () => {
    api.watchtower = { update_required: true, min_version: "0.3.3", version: "0.3.0", download_url: null };
    render(<Harness step={{ ...JANE, channel: "linkedin_connect" }} />);
    fireEvent.click(screen.getByRole("button", { name: "Go" }));
    expect(await screen.findByRole("dialog", { name: /Update Watchtower/ })).toBeTruthy();
    expect(api.sendNow).not.toHaveBeenCalled();
  });
});
