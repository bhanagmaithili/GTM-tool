import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ToneStatus } from "@/shared/api/generated/model";
import { ReplyToneCard } from "./ReplyToneCard";

const api = vi.hoisted(() => ({ data: null as unknown, put: vi.fn(), preview: vi.fn(), run: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ setQueryData: vi.fn() }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({
  useGetReplyToneRead: () => ({ data: api.data, isLoading: false, error: null }),
  getGetReplyToneReadQueryKey: () => ["tone"],
  switchReplyToneRead: api.put,
  previewReplyToneBackfill: api.preview,
  runReplyToneBackfill: api.run,
}));

const status = (fields: Partial<ToneStatus> = {}): ToneStatus => ({ on: false, can_edit: true, cap_per_hour: 200, per_pass: 50, reads_24h: 12, waiting: 3, last_read_at: null, backfill_queued: false, note: null, ...fields });
const preview = { days: 60, replies: 40, read_now: 1, estimated_cost_usd: 0.03, per_read_usd: 0.0001, note: null, samples: [{ campaign: "Beacon 19", person: "Ann Lee", replied_on: "2026-11-01", reply: "Yes", tone: "positive", sure: "high", why: "Asks for a call" }] };

describe("Settings: Reply tone read", () => {
  beforeEach(() => {
    api.put.mockReset();
    api.preview.mockReset();
    api.run.mockReset();
    api.data = status();
    api.put.mockResolvedValue(status({ on: true }));
    api.preview.mockResolvedValue(preview);
    api.run.mockResolvedValue(status({ backfill_queued: true }));
  });

  it("starts off, shows the caps and the status line", () => {
    render(<ReplyToneCard canEdit />);
    expect(screen.getByRole("switch").getAttribute("aria-checked")).toBe("false");
    expect(screen.getByText(/capped at 200 an hour/)).toBeTruthy();
    expect(screen.getByTestId("tone-status").textContent).toMatch(/12 read in the last 24 hours · 3 waiting to be read · last read never/);
  });

  it("turns it on", async () => {
    render(<ReplyToneCard canEdit />);
    fireEvent.click(screen.getByRole("switch"));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith({ on: true }));
  });

  it("can't be changed by a non-admin", () => {
    api.data = status({ can_edit: false });
    render(<ReplyToneCard canEdit />);
    expect((screen.getByRole("switch") as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Preview" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("shows the dry run first, and only Run it queues the 60 days", async () => {
    render(<ReplyToneCard canEdit />);
    expect(screen.queryByRole("button", { name: "Run it" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    expect((await screen.findByTestId("tone-preview")).textContent).toMatch(/40 replies from the last 60 days.*\$0\.03/);
    expect(api.run).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Run it" }));
    await waitFor(() => expect(api.run).toHaveBeenCalledTimes(1));
  });
});
