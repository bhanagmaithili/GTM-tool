import { useState } from "react";

import { isApiError } from "@/shared/api/http";
import { Button, Field, Input, Textarea, toast } from "@/shared/ui";
import { cn } from "@/shared/lib/cn";

import { useCapture, type CaptureResult, type Rating } from "./api";

const RATINGS: { value: Rating; label: string; on: string }[] = [
  { value: "hot", label: "Hot", on: "border-danger bg-danger/10 text-danger" },
  { value: "warm", label: "Warm", on: "border-warning bg-warning/10 text-warning" },
  { value: "cold", label: "Cold", on: "border-line-strong bg-surface-overlay text-fg" },
];
const EMPTY = { name: "", company: "", email: "", title: "", note: "" };

/** One booth conversation, built for a thumb: person, company, hot / warm / cold and a typed note. It never makes an account, person or deal. */
export function CaptureForm({ eventId, eventName }: { eventId: string; eventName: string }) {
  const [draft, setDraft] = useState(EMPTY);
  const [rating, setRating] = useState<Rating | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<{ name: string; result: CaptureResult }[]>([]);
  const capture = useCapture(eventId);
  const set = (key: keyof typeof EMPTY) => (event: { target: { value: string } }) => setDraft((current) => ({ ...current, [key]: event.target.value }));
  const ready = draft.name.trim() && (draft.company.trim() || draft.email.trim()) && rating;

  const save = () => {
    if (!rating) return;
    setError(null);
    capture.mutate(
      { name: draft.name.trim(), company: draft.company.trim() || null, email: draft.email.trim() || null, title: draft.title.trim() || null, note: draft.note.trim() || null, rating },
      {
        onSuccess: (result) => {
          setSaved((current) => [{ name: draft.name.trim(), result }, ...current]);
          setDraft(EMPTY);
          setRating(null);
        },
        onError: (problem) => {
          const message = isApiError(problem) ? problem.message : "That didn't save. Try again.";
          setError(message);
          toast.error(message);
        },
      },
    );
  };

  return (
    <div className="flex flex-col gap-4" data-tour="event-capture">
      <p className="text-fg-muted">Everyone you talk to at {eventName}. It saves as an event lead and finds the account if we already have it.</p>
      <Field label="Person">
        <Input className="h-12 text-base" autoComplete="off" value={draft.name} onChange={set("name")} placeholder="Name" />
      </Field>
      <Field label="Company">
        <Input className="h-12 text-base" autoComplete="off" value={draft.company} onChange={set("company")} placeholder="Company or website" />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Title">
          <Input className="h-12 text-base" autoComplete="off" value={draft.title} onChange={set("title")} />
        </Field>
        <Field label="Email (if you have it)">
          <Input className="h-12 text-base" inputMode="email" autoComplete="off" value={draft.email} onChange={set("email")} />
        </Field>
      </div>
      <div role="radiogroup" aria-label="How hot" className="grid grid-cols-3 gap-2" data-tour="event-rating">
        {RATINGS.map((option) => (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={rating === option.value}
            onClick={() => setRating(option.value)}
            className={cn("h-14 rounded-lg border text-base font-semibold", rating === option.value ? option.on : "border-line bg-surface text-fg-muted")}
          >
            {option.label}
          </button>
        ))}
      </div>
      <Field label="Note">
        <Textarea className="min-h-28 text-base" value={draft.note} onChange={set("note")} placeholder="What they said, what they need. Use your keyboard's mic to dictate." />
      </Field>
      {error ? <p role="alert" className="text-danger">{error}</p> : null}
      <Button variant="primary" className="h-12 w-full text-base" disabled={!ready || capture.isPending} onClick={save}>
        {capture.isPending ? "Saving..." : "Save lead"}
      </Button>
      {saved.length ? (
        <ul className="flex flex-col gap-2" aria-label="Saved in this session">
          {saved.map(({ name, result }, index) => (
            <li key={`${result.lead_id}-${index}`} className="rounded-lg border border-line bg-surface-raised px-3 py-2">
              <span className="font-medium">{name}</span> saved{result.existing ? " (already on the list)" : ""}.{" "}
              {result.account ? `Matches ${result.account.name}${result.account.owner ? `, owned by ${result.account.owner}` : ""}.` : "No account in the CRM yet."}
              {result.account?.open_deal_name ? ` Open deal: ${result.account.open_deal_name} (linked, no new deal).` : ""}
              {result.assigned_to ? ` Goes to ${result.assigned_to}.` : ""}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
