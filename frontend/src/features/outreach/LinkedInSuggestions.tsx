import { useAnswerSuggestion, useSuggestions, type Suggestion } from "@/features/settings/watchtower/catchUp";
import { isApiError } from "@/shared/api/http";
import { formatDate } from "@/shared/lib/format";
import { Button, toast } from "@/shared/ui";
import { LinkedInIcon, PersonLink } from "./PersonLink";
import { publicLinkedIn } from "./publicLinkedIn";
import { SuggestionHeld } from "./SuggestionHeld";

/** How many "Is this them?" questions are open for the rep. The Watchtower section of Review & send shows when this or its cards are not zero. */
export function useSuggestionCount(): number {
  return useSuggestions().data?.items.length ?? 0;
}

const Heading = ({ children }: { children: string }) => <p className="text-xs font-semibold tracking-wide text-fg-muted uppercase">{children}</p>;

function why(item: Suggestion): string {
  const parts = [item.why.name_matches ? "The name matches." : null, item.why.company_matches ? `The LinkedIn headline mentions ${item.crm.company}.` : null, item.read.seen_on ? `Seen on ${formatDate(item.read.seen_on)}.` : null];
  return parts.filter(Boolean).join(" ");
}

function Card({ item, busy, onAnswer }: { item: Suggestion; busy: boolean; onAnswer: (said: "yes" | "no") => void }) {
  const { read, crm } = item;
  return (
    <li className="flex flex-col gap-2 px-3 py-3 text-sm" aria-label={`Is this ${crm.name}?`}>
      <div className="grid gap-3 md:grid-cols-2">
        <div className="flex min-w-0 flex-col gap-0.5">
          <Heading>What Watchtower read on LinkedIn</Heading>
          <p className="flex flex-wrap items-center gap-1.5 font-medium break-words text-fg">
            {read.name ?? "No name was kept"}
            <LinkedInIcon url={read.linkedin_url} name={read.name ?? crm.name} />
          </p>
          {read.headline ? <p className="break-words text-fg">{read.headline}</p> : null}
          {read.company ? <p className="break-words text-fg-muted">Company: {read.company}</p> : null}
          <p className="text-xs text-fg-muted">
            {read.kind_label[0].toUpperCase() + read.kind_label.slice(1)}
            {read.seen_on ? ` on ${formatDate(read.seen_on)}` : ""}.
          </p>
          {read.linkedin_url ? null : <p className="text-xs text-fg-muted">No public profile address read.</p>}
        </div>
        <div className="flex min-w-0 flex-col gap-0.5">
          <Heading>Who in the CRM we think it is</Heading>
          <p className="font-medium break-words text-fg">
            <PersonLink id={crm.id} name={crm.name} linkedinUrl={crm.linkedin_url ?? null} />
          </p>
          {crm.title ? <p className="break-words text-fg">{crm.title}</p> : null}
          {crm.company ? <p className="break-words text-fg-muted">{crm.company}</p> : null}
          {crm.linkedin_url && publicLinkedIn(crm.linkedin_url) === null ? <p className="text-xs text-fg-muted">Their stored LinkedIn address is not a public profile.</p> : null}
        </div>
      </div>
      <p className="text-xs text-fg-muted">{why(item)}</p>
      <SuggestionHeld lines={item.held ?? []} />
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium text-fg">Are you okay with it?</span>
        <Button size="sm" disabled={busy} aria-label={`Yes, ${crm.name}`} onClick={() => onAnswer("yes")}>
          Yes
        </Button>
        <Button size="sm" variant="ghost" disabled={busy} aria-label={`No, ${crm.name}`} onClick={() => onAnswer("no")}>
          No
        </Button>
      </div>
    </li>
  );
}

/** The rep's own pending "Is this them?" cards, both sides side by side, for the Watchtower section of Review & send (rows of its list). Renders nothing when there are none. */
export function LinkedInSuggestions({ onAnswered }: { onAnswered: () => void }) {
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
          toast.success(said === "yes" ? "Saved: that's them" : "Noted: not them", { description: item.crm.name });
        },
        onError: (error) => toast.error(isApiError(error) ? error.message : "That didn't save"),
      },
    );
  return (
    <>
      <li className="bg-surface-overlay px-3 py-2 text-sm">
        <span className="font-semibold text-fg">
          {items.length} {items.length === 1 ? "person" : "people"} to confirm: is this them?
        </span>{" "}
        <span className="text-xs text-fg-muted">Watchtower saw someone on LinkedIn who may be one of your people. Yes counts it for them; No won&apos;t ask about that profile again.</span>
      </li>
      {items.map((item) => (
        <Card key={item.id} item={item} busy={answer.isPending} onAnswer={(said) => reply(item, said)} />
      ))}
    </>
  );
}
