import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { CommentDialog, IgnoreDialog } from "./ReviewDialogs";

const api = vi.hoisted(() => ({
  ignore: vi.fn(async () => ({ changed: 2, skipped: [] })),
  comment: vi.fn(async () => ({ changed: 1, skipped: [] })),
  upload: vi.fn(async () => ({ changed: 1, skipped: [] })),
}));
const voice = vi.hoisted(() => ({ note: null as Blob | null }));

vi.mock("@/shared/api/generated/sourcing/sourcing", () => ({ ignoreSourcedAccounts: api.ignore, commentOnSourcedAccounts: api.comment }));
vi.mock("@/shared/api/legacySourcing", () => ({ uploadVoiceComment: api.upload }));
vi.mock("./useRefreshSourcing", () => ({ useRefreshSourcing: () => vi.fn(), reportResult: vi.fn(), reportError: vi.fn() }));
vi.mock("./useVoiceNote", () => ({ useVoiceNote: () => ({ recording: false, elapsed: 0, note: voice.note, error: null, start: vi.fn(), stop: vi.fn(), clear: vi.fn() }) }));

const DEFAULTS = { not_a_fit: "2027-04-30", review_later: "2027-01-30" };

function wrap(node: React.ReactNode) {
  return render(<TooltipProvider>{node}</TooltipProvider>);
}

describe("Ignore dialog", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    voice.note = null;
  });

  it("sends the reason alone when Not a fit decides the date", async () => {
    const done = vi.fn();
    wrap(<IgnoreDialog ids={["a", "b"]} defaults={DEFAULTS} onClose={vi.fn()} onDone={done} />);
    expect(screen.getByText(/Can be researched again from .*2027/)).toBeTruthy();
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Ignore" })));
    expect(api.ignore).toHaveBeenCalledWith({ ids: ["a", "b"], reason: "not_a_fit", review_after: undefined, comment: undefined });
    expect(done).toHaveBeenCalled();
  });

  it("starts Review later on the workspace's date and takes a chosen one", async () => {
    wrap(<IgnoreDialog ids={["a"]} defaults={DEFAULTS} onClose={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "review_later" } });
    const date = screen.getByLabelText("Review on") as HTMLInputElement;
    expect(date.value).toBe("2027-01-30");
    fireEvent.change(date, { target: { value: "2026-12-25" } });
    fireEvent.change(screen.getByLabelText("Comment (optional)"), { target: { value: " Next year " } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Ignore" })));
    expect(api.ignore).toHaveBeenCalledWith({ ids: ["a"], reason: "review_later", review_after: "2026-12-25", comment: "Next year" });
  });

  it("uploads a spoken note beside the decision", async () => {
    voice.note = new Blob(["sound"]);
    wrap(<IgnoreDialog ids={["a"]} defaults={DEFAULTS} onClose={vi.fn()} />);
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Ignore" })));
    expect(api.upload).toHaveBeenCalledWith(voice.note, ["a"], "note");
  });
});

describe("Comment dialog", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    voice.note = null;
  });

  it("needs something said before it can send", async () => {
    wrap(<CommentDialog ids={["a"]} onClose={vi.fn()} />);
    const send = screen.getByRole("button", { name: "Send for rework" }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("What should change?"), { target: { value: " Check the size " } });
    expect(send.disabled).toBe(false);
    await act(async () => fireEvent.click(send));
    expect(api.comment).toHaveBeenCalledWith({ ids: ["a"], text: "Check the size" });
    expect(api.upload).not.toHaveBeenCalled();
  });

  it("sends a recording instead of text when there is one", async () => {
    voice.note = new Blob(["sound"]);
    wrap(<CommentDialog ids={["a", "b"]} onClose={vi.fn()} />);
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Send for rework" })));
    expect(api.upload).toHaveBeenCalledWith(voice.note, ["a", "b"], "comment");
    expect(api.comment).not.toHaveBeenCalled();
  });
});
