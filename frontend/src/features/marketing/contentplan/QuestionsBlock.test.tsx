import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { QuestionsBlock } from "./QuestionsBlock";
import type { QuestionsResult, SlotItem } from "./planApi";

const h = vi.hoisted(() => ({ find: vi.fn(), result: null as QuestionsResult | null, fail: null as unknown }));
vi.mock("./planApi", () => ({
  useFindQuestions: () => ({ isPending: false, mutate: (topic: string, opts: { onSuccess: (r: QuestionsResult) => void; onError: (e: unknown) => void }) => { h.find(topic); if (h.fail) opts.onError(h.fail); else if (h.result) opts.onSuccess(h.result); } }),
}));

const slot = (more: Partial<SlotItem> = {}) => ({ slot_state: "to_plan", project: false, ...more }) as SlotItem;
const found = (more: Partial<QuestionsResult> = {}): QuestionsResult => ({ items: [{ question: "How do you cut implementation time?", url: "https://reddit.com/r/SaaS/x", source: "reddit.com", published: null }, { question: "Why do rollouts slip?", url: "https://quora.com/y", source: "quora.com", published: null }], searches: 3, calls_left_today: 47, daily_cap: 50, note: null, ...more });

describe("QuestionsBlock", () => {
  beforeEach(() => { h.find.mockReset(); h.result = null; h.fail = null; });
  it("needs a topic first, and is hidden for a started slot and a project", () => {
    render(<QuestionsBlock item={slot()} topic={null} questions={[]} onChange={vi.fn()} />);
    expect((screen.getByRole("button", { name: "Find questions" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/Type a topic above first/)).toBeTruthy();
    expect(render(<QuestionsBlock item={slot({ slot_state: "triggered" })} topic="x" questions={[]} onChange={vi.fn()} />).container.textContent).toBe("");
    expect(render(<QuestionsBlock item={slot({ project: true })} topic="x" questions={[]} onChange={vi.fn()} />).container.textContent).toBe("");
  });
  it("searches only when clicked, lists the questions, and Answer this keeps one on the brief", async () => {
    h.result = found();
    const onChange = vi.fn();
    render(<QuestionsBlock item={slot()} topic=" SaaS implementation " questions={["Existing question?"]} onChange={onChange} />);
    expect(h.find).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Find questions" }));
    expect(h.find).toHaveBeenCalledWith("SaaS implementation");
    expect(screen.getByText("47 searches left today.")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Answer this: Why do rollouts slip?" }));
    expect(onChange).toHaveBeenCalledWith(["Existing question?", "Why do rollouts slip?"]);
  });
  it("lists the chosen questions with a way to remove one, and does not offer a chosen question again", async () => {
    h.result = found();
    const onChange = vi.fn();
    render(<QuestionsBlock item={slot()} topic="x" questions={["Why do rollouts slip?"]} onChange={onChange} />);
    await userEvent.click(screen.getByRole("button", { name: "Find questions" }));
    expect(screen.queryByRole("button", { name: "Answer this: Why do rollouts slip?" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Remove: Why do rollouts slip?" }));
    expect(onChange).toHaveBeenCalledWith([]);
  });
  it("says why when the search is refused", async () => {
    h.fail = new Error("x");
    render(<QuestionsBlock item={slot()} topic="x" questions={[]} onChange={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Find questions" }));
    expect(screen.getByRole("alert").textContent).toContain("could not be searched");
  });
});
