import { useState } from "react";
import { Link } from "react-router-dom";

import { useGetAccount } from "@/shared/api/generated/accounts/accounts";
import type { ProspectDetail, ProspectOptions } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { Button } from "@/shared/ui";
import type { TouchChannel } from "@/features/sequences/LogTouchDialog";
import { AccountGlance } from "./overview/AccountGlance";
import { HeadsUp } from "./overview/HeadsUp";
import { NowCard } from "./overview/NowCard";
import { HowTheyCameIn } from "./overview/HowTheyCameIn";
import { WhyThisPerson } from "./overview/WhyThisPerson";
import { OverviewSection as Section } from "./OverviewSection";

/** The old call prep and the account's old brief: written before the agents, by old research, so they're kept and labelled. */
function OlderResearch({ prospect: p, accountHref }: { prospect: ProspectDetail; accountHref: string | null }) {
  const account = useGetAccount(p.account?.id ?? "", { query: { enabled: Boolean(p.account) } });
  const a = account.data;
  const parts = a
    ? [
        { label: "Thesis", text: a.account_thesis },
        { label: "Why now", text: a.why_now },
        { label: "Beacon angle", text: a.beacon_angle },
      ].filter((part) => part.text?.trim())
    : [];
  const hasPrep = Boolean(p.conversation_starter?.trim() || p.talking_points.length || p.personalization_notes?.trim());
  if (!hasPrep && !parts.length) return null;
  return (
    <details className="group">
      <summary className="cursor-pointer list-none text-sm text-fg-muted select-none hover:text-fg">▸ Older research (before the agents, may be out of date)</summary>
      <div className="mt-2 flex flex-col gap-3 rounded-lg border border-line-subtle px-3.5 py-3 text-sm">
        {p.conversation_starter?.trim() ? <blockquote className="border-l-2 border-line pl-3 text-fg-muted">{p.conversation_starter}</blockquote> : null}
        {p.talking_points.length ? (
          <ul className="list-disc space-y-1 pl-5 text-fg-muted marker:text-fg-subtle">
            {p.talking_points.filter((point) => point !== p.conversation_starter).slice(0, 6).map((point) => (
              <li key={point}>{point}</li>
            ))}
          </ul>
        ) : null}
        {p.personalization_notes?.trim() ? <p className="whitespace-pre-line text-fg-muted">{p.personalization_notes}</p> : null}
        {parts.length ? (
          <dl className="flex flex-col gap-2">
            {parts.map((part) => (
              <div key={part.label}>
                <dt className="text-xs text-fg-subtle">{part.label}</dt>
                <dd className="whitespace-pre-line text-fg-muted">{part.text}</dd>
              </div>
            ))}
          </dl>
        ) : null}
        {accountHref ? (
          <Link to={accountHref} className="text-xs font-medium text-accent hover:underline">
            Open the account
          </Link>
        ) : null}
      </div>
    </details>
  );
}

interface Props {
  prospect: ProspectDetail;
  options: ProspectOptions | undefined;
  accountHref: string | null;
  now: Date;
  /** Reviewers and admins: they also see a domain to confirm. */
  reviewer: boolean;
  /** May answer "Waiting for review" on this person. */
  canReview: boolean;
  canCall: boolean;
  canEdit: boolean;
  isOwner: boolean;
  onCall: () => void;
  onCallStep: (taskId: string) => void;
  onTouchStep: (channel: TouchChannel, taskId: string) => void;
  onSequence: () => void;
  onComment: () => void;
}

/** What to know, where they stand, why them, and the account in a glance. Each block hides itself when it has nothing to say. */
export function ProspectOverview({ prospect: p, options, accountHref, now, reviewer, canReview, canCall, canEdit, isOwner, onCall, onCallStep, onTouchStep, onSequence, onComment }: Props) {
  const [allNotes, setAllNotes] = useState(false);
  const notes = allNotes ? p.notes : p.notes.slice(0, 3);

  return (
    <div className="flex flex-col gap-5 py-5">
      <HeadsUp prospect={p} now={now} reviewer={reviewer} />
      <NowCard prospect={p} options={options} now={now} canCall={canCall} canEdit={canEdit} isOwner={isOwner} reviewer={canReview} onCall={onCall} onCallStep={onCallStep} onTouchStep={onTouchStep} onSequence={onSequence} onComment={onComment} />
      <WhyThisPerson prospect={p} />
      <HowTheyCameIn prospect={p} />
      <AccountGlance prospect={p} now={now} />

      {p.notes.length ? (
        <Section
          title={`Notes (${p.notes.length})`}
          action={
            p.notes.length > 3 ? (
              <Button size="xs" variant="ghost" onClick={() => setAllNotes(!allNotes)}>
                {allNotes ? "Show fewer" : "Show all"}
              </Button>
            ) : undefined
          }
        >
          <ul className="flex flex-col gap-2">
            {notes.map((note, index) => (
              <li key={`${note.at}-${index}`} className="rounded-lg bg-surface-raised px-3 py-2 text-sm">
                <p className="whitespace-pre-line text-fg">{note.body}</p>
                <p className="mt-1 text-xs text-fg-subtle">
                  {note.author ?? "The system"}
                  {note.at ? ` · ${formatRelative(note.at, now)}` : ""}
                </p>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      <OlderResearch prospect={p} accountHref={accountHref} />
    </div>
  );
}
