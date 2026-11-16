import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Preview, PreviewItem } from "@/shared/api/generated/model";
import { PreviewPanel } from "./PreviewPanel";

const api = vi.hoisted(() => ({ preview: vi.fn(), write: vi.fn(), test: vi.fn() }));
vi.mock("@/shared/api/generated/sequences/sequences", () => ({ previewSequence: api.preview, writeSequencePreview: api.write, sendSequenceTestEmail: api.test }));
vi.mock("./ProspectSearch", () => ({
  ProspectSearch: ({ onPick }: { onPick: (person: { id: string; name: string }) => void }) => <button onClick={() => onPick({ id: "p1", name: "Dana Lee" })}>Pick Dana</button>,
}));

const item = (over: Partial<PreviewItem> = {}): PreviewItem => ({ number: 1, kind: "email", drafted: true, goal: "Say hello", written: null, summary: "Email", at: "2026-11-13T10:00:00Z", local: "Fri 13 Nov, 10:00", subject: null, body: null, skipped: null, missing: [], ...over });
const example: Preview = { signed_as: "The Beacon team", person: "Ada Example (an example)", timezone: "UTC", items: [item()], real: false, thin: [], writes_left: 0, write_blocked: null };
const real = (over: Partial<Preview> = {}): Preview => ({ signed_as: "Priya Nair", person: "Dana Lee", timezone: "UTC", items: [item(), item({ number: 2, drafted: false, goal: null, body: "Hi Dana, still worth a call?" })], real: true, thin: ["There's no research on Acme yet, so what's written will be general."], writes_left: 30, write_blocked: null, test_from: [], ...over });

async function pickDana(found: Preview) {
  api.preview.mockResolvedValueOnce(example).mockResolvedValue(found);
  render(<PreviewPanel sequenceId="s1" savedAt="t0" />);
  fireEvent.click(await screen.findByRole("button", { name: "Pick Dana" }));
  await screen.findByText("See what would really be written for Dana.");
}

describe("The sequence preview for a real prospect", () => {
  beforeEach(() => {
    api.preview.mockReset();
    api.write.mockReset();
    api.test.mockReset();
    api.test.mockResolvedValue({ to: "ada@beacon.li", sent_from: "ada@beacon.li", sent: 1 });
  });

  it("says who the preview is signed by, never the viewer", async () => {
    api.preview.mockResolvedValue(real());
    render(<PreviewPanel sequenceId="s1" savedAt="t0" />);
    expect(await screen.findByText(/Preview as Priya Nair/)).toBeTruthy();
  });

  it("says a written step needs a real prospect while it shows the example person", async () => {
    api.preview.mockResolvedValue(example);
    render(<PreviewPanel sequenceId="s1" savedAt="t0" />);
    expect(await screen.findByText(/Pick a real prospect to see what it would write/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Write/ })).toBeNull();
  });

  it("shows what's thin in orange and asks the writer for one step", async () => {
    await pickDana(real());
    expect(screen.getByText("There's no research on Acme yet, so what's written will be general.")).toBeTruthy();
    expect(screen.getByText(/Nobody is added to the campaign and nothing is sent. 30 left this hour./)).toBeTruthy();
    expect(screen.getByText("Hi Dana, still worth a call?")).toBeTruthy(); // a step with its own words shows them, with no button
    api.write.mockResolvedValue(real({ items: [item({ written: { status: "writing", asked_at: "2026-11-13T10:00:00Z" } })], writes_left: 29 }));
    fireEvent.click(screen.getByRole("button", { name: "Write it for Dana" }));
    await waitFor(() => expect(api.write).toHaveBeenCalledWith("s1", { prospect_id: "p1", numbers: [1], draft: true }));
    expect(await screen.findByText(/Writing it for Dana/)).toBeTruthy();
  });

  it("offers to write a step's AI pieces for a real prospect, and shows a held one with its gap", async () => {
    const own = { number: 1, drafted: false, ai_pieces: 1, goal: null, body: "Hi Dana, {{ai: one sentence about their recent work}} Worth a call?" };
    await pickDana(real({ items: [item(own)], thin: [] }));
    expect(screen.getByText(/The parts in \{\{ai: …\}\} are written for each person/)).toBeTruthy();
    api.write.mockResolvedValue(
      real({ items: [item({ ...own, written: { status: "failed", asked_at: "2026-11-14T10:00:00Z", note: "Not written for this person: nothing recent about this company.", body: "Hi Dana, {{ai: one sentence about their recent work}} Worth a call?" } })], thin: [] }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Write it for Dana" }));
    await waitFor(() => expect(api.write).toHaveBeenCalledWith("s1", { prospect_id: "p1", numbers: [1], draft: true }));
    expect(await screen.findByText(/Not written for this person: nothing recent about this company/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Ask again" })).toBeTruthy();
  });

  it("shows the words the writer wrote, as an example", async () => {
    await pickDana(real({ items: [item({ written: { status: "written", subject: "Quick question, Dana", body: "Hi Dana,\n\nSaw the news about Acme.", asked_at: "2026-11-13T10:00:00Z" } })] }));
    expect(screen.getByText("Quick question, Dana")).toBeTruthy();
    expect(screen.getByText(/Saw the news about Acme\./)).toBeTruthy();
    expect(screen.getByText(/The real draft is written nearer its day and can differ\./)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Write again" })).toBeTruthy();
  });

  it("reopens on the last prospect previews were written for, and lists the others to switch to", async () => {
    const recent = [
      { prospect_id: "p1", name: "Dana Lee", asked_at: "2026-11-13T10:00:00Z" },
      { prospect_id: "p2", name: "Mo Lee", asked_at: "2026-11-12T10:00:00Z" },
    ];
    api.preview.mockImplementation(async (_id: string, body: { prospect_id: string | null }) =>
      body.prospect_id ? real({ recent, items: [item({ written: { status: "written", body: "Hi Dana, saw the news.", asked_at: "2026-11-13T10:00:00Z", earlier: true } })] }) : { ...example, recent },
    );
    render(<PreviewPanel sequenceId="s1" savedAt="t0" />);
    expect(await screen.findByText("Hi Dana, saw the news.")).toBeTruthy();
    expect(api.preview).toHaveBeenLastCalledWith("s1", { prospect_id: "p1", start_at: null, draft: true });
    expect(screen.getByText(/before this step was last saved/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Mo Lee" }));
    await waitFor(() => expect(api.preview).toHaveBeenLastCalledWith("s1", { prospect_id: "p2", start_at: null, draft: true }));
    // Clearing the person is the rep's choice: it doesn't jump back to the last one.
    fireEvent.click(screen.getByRole("button", { name: "Use the example person instead" }));
    await waitFor(() => expect(api.preview).toHaveBeenLastCalledWith("s1", { prospect_id: null, start_at: null, draft: true }));
    expect(screen.getByRole("button", { name: "Dana Lee" })).toBeTruthy();
  });

  it("no longer says who the example is or their time zone above the steps", async () => {
    api.preview.mockResolvedValue(example);
    render(<PreviewPanel sequenceId="s1" savedAt="t0" />);
    await screen.findByText(/Pick a real prospect to see what it would write/);
    expect(screen.queryByText(/Ada Example/)).toBeNull();
    expect(screen.queryByText(/UTC time/)).toBeNull();
  });

  it("shows the writer's own reason in orange when it declines", async () => {
    await pickDana(real({ items: [item({ written: { status: "failed", note: "Not written: nothing known about their role.", asked_at: "2026-11-13T10:00:00Z" } })] }));
    expect(screen.getByText("Not written: nothing known about their role.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Ask again" })).toBeTruthy();
  });

  it("can't ask when the writer is off or the hour's previews are used", async () => {
    await pickDana(real({ write_blocked: "The writer is switched off or has no agent yet.", writes_left: 30 }));
    expect((screen.getByRole("button", { name: "Write all" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Write it for Dana" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getAllByText("The writer is switched off or has no agent yet.").length).toBeGreaterThan(0);
  });

  describe("Send test email", () => {
    const senders = [
      { inbox_id: null, email: "ada@beacon.li", kind: "own" as const },
      { inbox_id: "i1", email: "ada@trybeacon.co", kind: "mailbox" as const },
    ];
    const written = item({ written: { status: "written", subject: "Quick question, Dana", body: "Hi Dana", asked_at: "2026-11-13T10:00:00Z" } });
    const ownWords = item({ number: 2, drafted: false, goal: null, subject: "A question", body: "Hi Dana, still worth a call?" });

    it("sends a written step and a step with its own words to the rep, from their own email by default", async () => {
      await pickDana(real({ items: [written, ownWords], test_from: senders }));
      expect((screen.getByLabelText("Send test emails from") as HTMLSelectElement).value).toBe("");
      const buttons = screen.getAllByRole("button", { name: "Send test email" });
      expect(buttons).toHaveLength(2);
      fireEvent.click(buttons[1]);
      await waitFor(() => expect(api.test).toHaveBeenCalledWith("s1", { prospect_id: "p1", number: 2, from_inbox_id: null, draft: true }));
    });

    it("sends from the outreach inbox the rep picks", async () => {
      await pickDana(real({ items: [written], test_from: senders }));
      fireEvent.change(screen.getByLabelText("Send test emails from"), { target: { value: "i1" } });
      fireEvent.click(screen.getByRole("button", { name: "Send test email" }));
      await waitFor(() => expect(api.test).toHaveBeenCalledWith("s1", { prospect_id: "p1", number: 1, from_inbox_id: "i1", draft: true }));
    });

    it("offers no test until the step is written, for a step that isn't an email, or with nowhere to send from", async () => {
      await pickDana(real({ items: [item(), item({ number: 2, kind: "linkedin", written: { status: "written", body: "Hi", asked_at: "2026-11-13T10:00:00Z" } })], test_from: senders }));
      expect(screen.queryByRole("button", { name: "Send test email" })).toBeNull();
    });

    it("has no test button when the rep has no mailbox that can send", async () => {
      await pickDana(real({ items: [written, ownWords], test_from: [] }));
      expect(screen.queryByRole("button", { name: "Send test email" })).toBeNull();
      expect(screen.queryByLabelText("Send test emails from")).toBeNull();
    });
  });
});
