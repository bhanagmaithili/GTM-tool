import { useState } from "react";

import type { DraftDetail } from "@/shared/api/generated/model";
import { suggestQuestion } from "@/shared/api/generated/faqs/faqs";
import { isApiError } from "@/shared/api/http";
import { Button, toast } from "@/shared/ui";

const list = <T,>(value: unknown): T[] => (Array.isArray(value) ? (value as T[]) : []);

/** Which approved FAQs the draft drew on, and any factual question no FAQ covered, which the rep can send to Suggestions. Shown only when the agent reported them. */
export function FaqUsed({ detail }: { detail: DraftDetail | null }) {
  const [sent, setSent] = useState<string[]>([]);
  const used = list<{ id: string; question: string }>(detail?.inputs?.faq_used);
  const gaps = list<string>(detail?.inputs?.faq_gap).filter((question) => typeof question === "string");
  if (!used.length && !gaps.length) return null;
  const send = async (question: string) => {
    try {
      await suggestQuestion({ question });
      setSent((current) => [...current, question]);
      toast.success("Sent to Suggestions");
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't send that");
    }
  };
  return (
    <div data-tour="draft-faq">
      {used.length ? (
        <>
          <p className="font-medium text-fg">FAQ used</p>
          {used.map((faq) => (
            <p key={faq.id} className="break-words">{faq.question}</p>
          ))}
        </>
      ) : null}
      {gaps.map((question) => (
        <div key={question} className="mt-1">
          <p className="font-medium text-warning">No approved FAQ covers this. Check the facts before you send.</p>
          <p className="break-words text-fg">{question}</p>
          <Button size="sm" variant="ghost" disabled={sent.includes(question)} onClick={() => void send(question)}>
            {sent.includes(question) ? "Sent" : "Send to Suggestions"}
          </Button>
        </div>
      ))}
    </div>
  );
}
