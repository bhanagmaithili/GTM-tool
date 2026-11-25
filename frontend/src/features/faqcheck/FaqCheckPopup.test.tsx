import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { FaqCheckResult, FaqCheckToday } from "@/shared/api/generated/model";
import { FaqCheckPopup } from "./FaqCheckPopup";

const api = vi.hoisted(() => ({ today: undefined as unknown, answer: vi.fn(), reply: undefined as unknown, invalidate: vi.fn() }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: api.invalidate }) }));
vi.mock("@/shared/api/generated/faq-check/faq-check", () => ({
  getGetFaqCheckTodayQueryKey: () => ["faq-check"],
  useGetFaqCheckToday: () => ({ data: api.today }),
  useAnswerFaqCheck: (options: { mutation?: { onSuccess?: (result: unknown) => void } }) => ({
    isPending: false,
    mutate: (variables: unknown) => {
      api.answer(variables);
      options.mutation?.onSuccess?.(api.reply);
    },
  }),
}));

const DUE: FaqCheckToday = { due: true, check_id: "c1", questions: [{ faq_id: "f1", question: "What does Beacon cost?" }, { faq_id: "f2", question: "Who is it for?" }] };
const RESULT: FaqCheckResult = {
  percent: 70,
  items: [
    { question: "What does Beacon cost?", your_answer: "Per seat", correct_answer: "Per workspace, not per seat.", match_percent: 40, mistakes: ["It isn't priced per seat."], missing: ["It is priced per workspace."] },
    { question: "Who is it for?", your_answer: "Implementation teams", correct_answer: "Implementation teams.", match_percent: 100, mistakes: [], missing: [] },
  ],
};
const answerBoth = () => {
  fireEvent.change(screen.getByLabelText(/Your answer to: What does Beacon cost/), { target: { value: "Per seat" } });
  fireEvent.change(screen.getByLabelText(/Your answer to: Who is it for/), { target: { value: "Implementation teams" } });
};

describe("The daily FAQ check", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.today = DUE;
    api.reply = RESULT;
  });

  it("asks two questions in a popup that can't be closed, and waits until both are answered", () => {
    render(<FaqCheckPopup />);
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("What does Beacon cost?")).toBeInTheDocument();
    expect(within(dialog).getByText("Who is it for?")).toBeInTheDocument();
    expect(within(dialog).queryByRole("button", { name: "Close" })).toBeNull();
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    const check = screen.getByRole("button", { name: "Check my answers" });
    expect(check).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Your answer to: What does Beacon cost/), { target: { value: "Per seat" } });
    expect(check).toBeDisabled(); // one answered is not both
    answerBoth();
    expect(check).toBeEnabled();
  });

  it("sends both answers, then shows the match, what was off and left out, and their answer beside the correct one, and Continue lets them in", () => {
    render(<FaqCheckPopup />);
    answerBoth();
    fireEvent.click(screen.getByRole("button", { name: "Check my answers" }));
    expect(api.answer).toHaveBeenCalledWith({ checkId: "c1", data: { answers: [{ faq_id: "f1", answer: "Per seat" }, { faq_id: "f2", answer: "Implementation teams" }] } });
    const dialog = screen.getByRole("dialog", { name: "You matched 70%" });
    const answers = within(dialog).getByTestId("faq-check-result").children; // one item per question; the lists of mistakes inside them are list items too
    const first = within(answers[0] as HTMLElement);
    expect(first.getByText("40% match")).toBeInTheDocument();
    expect(within(first.getByLabelText("What you said")).getByText("Per seat")).toBeInTheDocument();
    expect(within(first.getByLabelText("The correct answer")).getByText("Per workspace, not per seat.")).toBeInTheDocument();
    expect(first.getByText("It isn't priced per seat.")).toBeInTheDocument();
    expect(first.getByText("It is priced per workspace.")).toBeInTheDocument();
    expect(within(answers[1] as HTMLElement).getByText("You got it.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Continue to the CRM" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(api.invalidate).toHaveBeenCalled();
  });

  it("still shows the correct answers, and lets them continue, when the answers couldn't be marked", () => {
    api.reply = { percent: null, items: [{ question: "Who is it for?", your_answer: "Teams", correct_answer: "Implementation teams.", match_percent: null, mistakes: [], missing: [] }] };
    render(<FaqCheckPopup />);
    answerBoth();
    fireEvent.click(screen.getByRole("button", { name: "Check my answers" }));
    expect(screen.getByRole("dialog", { name: "Your answers" })).toHaveTextContent("We couldn't check them just now");
    expect(screen.getByText("Implementation teams.")).toBeInTheDocument();
    expect(screen.queryByText(/% match/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Continue to the CRM" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("shows nothing when no check is due", () => {
    api.today = { due: false, questions: [] };
    render(<FaqCheckPopup />);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
