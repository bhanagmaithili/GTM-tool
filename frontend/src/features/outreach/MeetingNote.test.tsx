import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { DraftCard } from "@/shared/api/generated/model";
import { MeetingNote } from "./MeetingNote";

vi.mock("./PauseCampaignButton", () => ({ PauseCampaignButton: () => <button type="button">Pause campaign</button> }));

const card = (meeting_note: DraftCard["meeting_note"]) =>
  ({ id: "d1", enrollment_id: "e1", status: "draft", contact: { name: "Dana Lee" }, account: { id: "a1", name: "Kyriba" }, meeting_note }) as DraftCard;

describe("The meeting note on a campaign card", () => {
  it("names who else at the account has a meeting booked and when, with Pause campaign beside it", () => {
    render(<MeetingNote card={card({ kind: "booked", account: "Kyriba", with_name: "Mia Chen", at: "2026-11-06T15:00:00Z", more: 2 })} readOnly={false} onChanged={vi.fn()} />);
    expect(screen.getByText(/^Meeting booked at Kyriba with Mia Chen, .+ \+2 more\. Pause this campaign until then if you'd rather wait\.$/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Pause campaign" })).toBeTruthy();
  });

  it("says a recent no-show or cancellation, with nothing to press", () => {
    const { rerender } = render(<MeetingNote card={card({ kind: "no_show", account: "Kyriba", with_name: "Mia Chen", at: "2026-11-02T15:00:00Z", more: 0 })} readOnly={false} onChanged={vi.fn()} />);
    expect(screen.getByText(/^No-show on .+ with Mia Chen at Kyriba\.$/)).toBeTruthy();
    rerender(<MeetingNote card={card({ kind: "cancelled", account: "Kyriba", with_name: "Mia Chen", at: "2026-11-02T15:00:00Z", more: 0 })} readOnly={false} onChanged={vi.fn()} />);
    expect(screen.getByText(/^Cancelled on .+ with Mia Chen at Kyriba\.$/)).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("isn't there without one", () => {
    const { container } = render(<MeetingNote card={card(null)} readOnly={false} onChanged={vi.fn()} />);
    expect(container.innerHTML).toBe("");
  });
});
