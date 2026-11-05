import { useInfiniteQuery } from "@tanstack/react-query";
import { CalendarDays, ExternalLink, Linkedin, ListPlus, Mail, MessageSquare, Phone, Sparkles, type LucideIcon } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import type { GetProspectTimelineKindItem, TimelineEvent, TimelinePage } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatDateTime, formatRelative, humanize } from "@/shared/lib/format";
import { Button, EmptyState, ErrorState, Skeleton, Tag, Tooltip } from "@/shared/ui";

import { EmailBody } from "./EmailBody";

const ICONS: Record<string, LucideIcon> = {
  call: Phone,
  email: Mail,
  linkedin: Linkedin,
  meeting: CalendarDays,
  comment: MessageSquare,
  note: MessageSquare,
  sequence_override: ListPlus,
};

export type TimelineKind = GetProspectTimelineKindItem;

const KINDS: { value: TimelineKind; label: string }[] = [
  { value: "email", label: "Emails" },
  { value: "call", label: "Calls" },
  { value: "linkedin", label: "LinkedIn" },
  { value: "meeting", label: "Meetings" },
  { value: "comment", label: "Comments" },
  { value: "change", label: "Changes" },
];

// Past this a note or summary folds, with a button to read the rest. An email shows whole, its history folded.
const FOLD_AT = 480;

const text = (value: unknown) => (typeof value === "string" && value.trim() ? value.trim() : null);

function Body({ body }: { body: string }) {
  const [open, setOpen] = useState(false);
  const long = body.length > FOLD_AT || body.split("\n").length > 8;
  return (
    <div className="mt-2 rounded-lg bg-surface-raised px-3 py-2">
      <p className={cn("text-sm break-words whitespace-pre-line text-fg", long && !open && "line-clamp-6")}>{body}</p>
      {long ? (
        <button type="button" onClick={() => setOpen(!open)} className="mt-1 text-xs font-medium text-accent hover:underline">
          {open ? "Show less" : "Show all"}
        </button>
      ) : null}
    </div>
  );
}

/** Who an email was from and to, when the sync kept it. */
function Recipients({ details }: { details: TimelineEvent["details"] }) {
  const parts = [
    ["From", text(details.email_from)],
    ["To", text(details.email_to)],
    ["Cc", text(details.email_cc)],
  ].filter((part): part is [string, string] => part[1] !== null);
  if (!parts.length) return null;
  return (
    <p className="mt-0.5 text-xs break-words text-fg-muted">
      {parts.map(([label, value], index) => (
        <span key={label}>
          {index ? " · " : ""}
          <span className="text-fg-subtle">{label}</span> {value}
        </span>
      ))}
    </p>
  );
}

/** The account, prospect and deal an event is on, each a link, for a history that spans records. */
function RecordLinks({ event }: { event: TimelineEvent }) {
  const links = [
    event.account ? { to: `/accounts/${event.account.id}`, name: event.account.name } : null,
    event.prospect ? { to: `/prospects/${event.prospect.id}`, name: event.prospect.name } : null,
    event.deal ? { to: `/deals/${event.deal.id}`, name: event.deal.name } : null,
  ].filter((link): link is { to: string; name: string } => link !== null);
  if (!links.length) return null;
  return (
    <div className="mt-0.5 text-xs text-fg-muted">
      {links.map((link, index) => (
        <span key={link.to}>
          {index ? " · " : ""}
          <Link to={link.to} className="hover:text-fg hover:underline">
            {link.name}
          </Link>
        </span>
      ))}
    </div>
  );
}

function EventRow({ event, showProspect, linkRecords }: { event: TimelineEvent; showProspect: boolean; linkRecords: boolean }) {
  const Icon = ICONS[event.kind] ?? (event.kind.startsWith("linkedin") ? Linkedin : Sparkles);
  const duration = typeof event.details.call_duration === "number" ? Math.round(event.details.call_duration / 60) : null;
  const context = [event.actor?.name, showProspect ? event.prospect?.name : null, event.deal?.name].filter(Boolean).join(" · ");
  // A meeting opens its page, where the prep, the recording and the result are.
  const meetingId = event.kind === "meeting" && event.id.startsWith("meeting:") ? event.id.slice("meeting:".length) : null;
  const recording = text(event.details.recording_url);
  return (
    <li className="group/event relative flex gap-3 pb-6 last:pb-0">
      {/* The rail joining one event to the next. */}
      <span aria-hidden className="absolute top-8 bottom-0 left-3.5 w-px bg-line group-last/event:hidden" />
      <span className="relative grid size-7 shrink-0 place-items-center rounded-full border border-line bg-surface">
        <Icon aria-hidden className="size-3.5 text-fg-muted" />
      </span>
      <div className="min-w-0 flex-1 pt-0.5">
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
          {meetingId ? (
            <Link to={`/meetings/${meetingId}`} className="font-medium text-fg hover:underline">
              {event.title}
            </Link>
          ) : (
            <span className="font-medium text-fg">{event.title}</span>
          )}
          {text(event.details.reply_category) ? <Tag>{text(event.details.reply_category)}</Tag> : null}
          <span className="text-xs text-fg-subtle">
            {humanize(event.kind)}
            {duration ? ` · ${duration} min` : ""}
            {event.details.recorded ? " · recorded by tl;dv" : ""}
          </span>
          <Tooltip content={formatDateTime(event.occurred_at)}>
            <span className="ml-auto text-xs whitespace-nowrap text-fg-subtle">{formatRelative(event.occurred_at)}</span>
          </Tooltip>
        </div>
        {linkRecords ? <RecordLinks event={event} /> : context ? <div className="mt-0.5 text-xs text-fg-muted">{context}</div> : null}
        {event.kind === "email" ? <Recipients details={event.details} /> : null}
        {event.body ? event.kind === "email" ? <EmailBody body={event.body} /> : <Body body={event.body} /> : null}
        {recording && /^https?:\/\//.test(recording) ? (
          <a href={recording} target="_blank" rel="noreferrer" className="mt-1.5 inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline">
            <ExternalLink aria-hidden className="size-3" /> Call recording
          </a>
        ) : null}
      </div>
    </li>
  );
}

interface Props {
  queryKey: readonly unknown[];
  fetchPage: (cursor: string | undefined, kinds: TimelineKind[], signal: AbortSignal) => Promise<TimelinePage>;
  empty: { title: string; description: string };
  /** On a prospect's own timeline their name on every event is noise. */
  showProspect?: boolean;
  /** Start filtered, for a link to one kind. */
  initialKinds?: TimelineKind[];
  /** Told each time the kinds picked change, to keep them in the page's address. */
  onKindsChange?: (kinds: TimelineKind[]) => void;
  /** Each event's account, prospect and deal as links, for a rep's history that spans records. */
  linkRecords?: boolean;
}

/** Calls, emails, LinkedIn touches, comments, stage changes and meetings, newest first. */
export function Timeline({ queryKey, fetchPage, empty, showProspect = true, initialKinds = [], onKindsChange, linkRecords = false }: Props) {
  const [kinds, setPicked] = useState<TimelineKind[]>(initialKinds);
  const setKinds = (next: TimelineKind[]) => {
    setPicked(next);
    onKindsChange?.(next);
  };
  const timeline = useInfiniteQuery({
    queryKey: [...queryKey, "infinite", kinds],
    queryFn: ({ pageParam, signal }) => fetchPage(pageParam || undefined, kinds, signal),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });

  const toggle = (kind: TimelineKind) => setKinds(kinds.includes(kind) ? kinds.filter((k) => k !== kind) : [...kinds, kind]);
  const filters = (
    <div className="mb-4 flex flex-wrap gap-1.5" role="group" aria-label="Show">
      <FilterChip pressed={!kinds.length} onClick={() => setKinds([])}>
        All
      </FilterChip>
      {KINDS.map((kind) => (
        <FilterChip key={kind.value} pressed={kinds.includes(kind.value)} onClick={() => toggle(kind.value)}>
          {kind.label}
        </FilterChip>
      ))}
    </div>
  );

  return (
    <div>
      {filters}
      <Events timeline={timeline} empty={kinds.length ? { title: "Nothing of these kinds", description: "Pick another kind, or All." } : empty} showProspect={showProspect} linkRecords={linkRecords} />
    </div>
  );
}

function FilterChip({ pressed, onClick, children }: { pressed: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      onClick={onClick}
      className={cn(
        "rounded-full border px-2.5 py-0.5 text-xs font-medium transition-colors",
        pressed ? "border-accent/40 bg-accent-soft text-fg" : "border-line text-fg-muted hover:border-fg-subtle hover:text-fg",
      )}
    >
      {children}
    </button>
  );
}

type Query = ReturnType<typeof useInfiniteQuery<TimelinePage, Error, { pages: TimelinePage[] }, readonly unknown[], string>>;

function Events({ timeline, empty, showProspect, linkRecords }: { timeline: Query; empty: Props["empty"]; showProspect: boolean; linkRecords: boolean }) {
  if (timeline.isLoading) {
    return (
      <div className="flex flex-col gap-3 py-3">
        {Array.from({ length: 4 }, (_, index) => (
          <Skeleton key={index} className="h-12 w-full" />
        ))}
      </div>
    );
  }
  if (timeline.error) {
    return <ErrorState title="Couldn't load the timeline" action={<Button onClick={() => void timeline.refetch()}>Try again</Button>} />;
  }
  const events = timeline.data?.pages.flatMap((page) => page.items) ?? [];
  if (events.length === 0) return <EmptyState title={empty.title} description={empty.description} />;
  return (
    <div>
      <ul>
        {events.map((event) => (
          <EventRow key={event.id} event={event} showProspect={showProspect} linkRecords={linkRecords} />
        ))}
      </ul>
      {timeline.hasNextPage ? (
        <div className="py-3 text-center">
          <Button size="sm" loading={timeline.isFetchingNextPage} onClick={() => void timeline.fetchNextPage()}>
            Load older activity
          </Button>
        </div>
      ) : null}
    </div>
  );
}
