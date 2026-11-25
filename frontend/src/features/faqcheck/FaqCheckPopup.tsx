import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getGetFaqCheckTodayQueryKey, useAnswerFaqCheck, useGetFaqCheckToday } from "@/shared/api/generated/faq-check/faq-check";
import type { CheckedAnswer, FaqCheckResult } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, Tag, Textarea, toast, type TagColor } from "@/shared/ui";

const colorOf = (percent: number | null | undefined): TagColor => (percent == null ? "gray" : percent >= 80 ? "green" : percent >= 50 ? "amber" : "red");

function Marked({ item }: { item: CheckedAnswer }) {
  const clean = item.match_percent != null && !item.mistakes.length && !item.missing.length;
  return (
    <li className="flex flex-col gap-2 rounded-lg border border-line p-3 text-sm">
      <div className="flex items-start justify-between gap-3">
        <p className="font-medium text-fg">{item.question}</p>
        {item.match_percent != null ? <Tag color={colorOf(item.match_percent)}>{`${item.match_percent}% match`}</Tag> : null}
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        <section aria-label="What you said" className="rounded-md bg-surface-raised p-2.5">
          <h3 className="mb-1 text-xs font-medium text-fg-muted">What you said</h3>
          <p className="whitespace-pre-wrap text-fg">{item.your_answer}</p>
        </section>
        <section aria-label="The correct answer" className="rounded-md bg-surface-raised p-2.5">
          <h3 className="mb-1 text-xs font-medium text-fg-muted">The correct answer</h3>
          <p className="whitespace-pre-wrap text-fg">{item.correct_answer}</p>
        </section>
      </div>
      {clean ? <p className="text-fg-muted">You got it.</p> : null}
      {item.mistakes.length ? (
        <div>
          <h3 className="text-xs font-medium text-fg-muted">What was off</h3>
          <ul className="ml-4 list-disc text-fg">{item.mistakes.map((line) => <li key={line}>{line}</li>)}</ul>
        </div>
      ) : null}
      {item.missing.length ? (
        <div>
          <h3 className="text-xs font-medium text-fg-muted">What you left out</h3>
          <ul className="ml-4 list-disc text-fg">{item.missing.map((line) => <li key={line}>{line}</li>)}</ul>
        </div>
      ) : null}
    </li>
  );
}

/**
 * The daily FAQ check (Rakesh, 25 Nov 2026): an AE or SDR answers two approved FAQs in their own words before going on, then sees how much they matched, what was off, and the
 * correct answer beside theirs. It can't be closed, and the server doesn't ask again for 24 hours. A percentage is only for them: whatever it is, Continue works.
 */
export function FaqCheckPopup() {
  const queryClient = useQueryClient();
  const today = useGetFaqCheckToday({ query: { staleTime: 5 * 60_000, retry: false } });
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [result, setResult] = useState<FaqCheckResult | null>(null);
  const [finished, setFinished] = useState(false);
  const check = useAnswerFaqCheck({
    mutation: {
      onSuccess: setResult,
      onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't check your answers. Try again."),
    },
  });
  const asked = today.data;
  if (finished || (!result && !asked?.due)) return null;
  const questions = asked?.questions ?? [];
  const ready = questions.length > 0 && questions.every((q) => (answers[q.faq_id] ?? "").trim());
  const submit = () => asked?.check_id && check.mutate({ checkId: asked.check_id, data: { answers: questions.map((q) => ({ faq_id: q.faq_id, answer: answers[q.faq_id] ?? "" })) } });
  const carryOn = () => {
    setFinished(true);
    void queryClient.invalidateQueries({ queryKey: getGetFaqCheckTodayQueryKey() });
  };

  return (
    <Dialog
      blocking
      open
      onOpenChange={() => undefined}
      title={result ? (result.percent == null ? "Your answers" : `You matched ${result.percent}%`) : `Today's ${questions.length === 1 ? "question" : `${questions.length} questions`}`}
      description={result ? (result.percent == null ? "We couldn't check them just now. Here are the correct answers." : "What you answered next to the correct answer.") : "Answer in your own words. The wording doesn't matter, the idea does."}
      className="w-[min(44rem,calc(100vw-2rem))]"
      footer={
        result ? (
          <Button variant="primary" onClick={carryOn}>
            Continue to the CRM
          </Button>
        ) : (
          <Button variant="primary" loading={check.isPending} disabled={!ready} onClick={submit}>
            Check my answers
          </Button>
        )
      }
    >
      {result ? (
        <ul className="flex flex-col gap-3" data-testid="faq-check-result">
          {result.items.map((item) => (
            <Marked key={item.question} item={item} />
          ))}
        </ul>
      ) : (
        <div className="flex flex-col gap-4">
          {questions.map((q, index) => (
            <label key={q.faq_id} className="flex flex-col gap-1.5 text-sm">
              <span className="text-xs text-fg-muted">{`Question ${index + 1} of ${questions.length}`}</span>
              <span className="font-medium text-fg">{q.question}</span>
              <Textarea aria-label={`Your answer to: ${q.question}`} rows={4} value={answers[q.faq_id] ?? ""} onChange={(event) => setAnswers({ ...answers, [q.faq_id]: event.target.value })} placeholder="Type your answer" />
            </label>
          ))}
        </div>
      )}
    </Dialog>
  );
}
