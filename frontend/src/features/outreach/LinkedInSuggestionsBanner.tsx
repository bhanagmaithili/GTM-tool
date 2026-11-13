import { Link } from "react-router-dom";

import { useAnswerSuggestion, useSuggestions, type Suggestion } from "@/features/settings/watchtower/catchUp";
import { isApiError } from "@/shared/api/http";
import { Button, toast } from "@/shared/ui";

const SHOWN = 5;

/** "Dana Reyes" -> "Dana R." Only a first name and a last initial are shown on this page. */
export function shortName(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length < 2) return parts[0] ?? "";
  return `${parts[0]} ${parts[parts.length - 1][0].toUpperCase()}.`;
}

interface Props {
  /** Read Review & send again after an answer. */
  onAnswered: () => void;
}

/** The rep's own pending "Is this them?" LinkedIn guesses, at the top of Review & send. Hidden when there are none. */
export function LinkedInSuggestionsBanner({ onAnswered }: Props) {
  const suggested = useSuggestions();
  const answer = useAnswerSuggestion();
  const items = suggested.data?.items ?? [];
  if (!items.length) return null;
  const reply = (item: Suggestion, said: "yes" | "no") =>
    answer.mutate(
      { id: item.id, answer: said },
      {
        onSuccess: () => {
          void suggested.refetch();
          onAnswered();
          toast.success(said === "yes" ? "Saved: that's them" : "Noted: not them");
        },
        onError: (error) => toast.error(isApiError(error) ? error.message : "That didn't save"),
      },
    );
  return (
    <section aria-label="LinkedIn people to confirm" className="flex flex-col gap-1.5 rounded-lg border border-line bg-surface-overlay px-3 py-2.5">
      <h2 className="text-sm font-semibold text-fg">{items.length} LinkedIn {items.length === 1 ? "person" : "people"} to confirm</h2>
      <ul className="flex flex-col gap-1">
        {items.slice(0, SHOWN).map((item) => (
          <li key={item.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
            <span className="min-w-0 flex-1 basis-56 break-words text-fg">
              {shortName(item.name)}
              {item.company ? ` at ${item.company}` : ""}: <span className="text-fg-muted">Is this them?</span>
            </span>
            <span className="flex shrink-0 items-center gap-1.5">
              <Button size="sm" disabled={answer.isPending} aria-label={`Yes, ${shortName(item.name)}`} onClick={() => reply(item, "yes")}>
                Yes
              </Button>
              <Button size="sm" variant="ghost" disabled={answer.isPending} aria-label={`No, ${shortName(item.name)}`} onClick={() => reply(item, "no")}>
                No
              </Button>
            </span>
          </li>
        ))}
      </ul>
      {items.length > SHOWN ? (
        <Link to="/settings/email" className="text-xs text-accent hover:underline">
          See all {items.length}
        </Link>
      ) : null}
    </section>
  );
}
