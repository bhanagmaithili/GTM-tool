import { CalendarDays, ChevronDown, Plus } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { createCrmEvent, getListCrmEventsQueryKey, useListCrmEvents } from "@/shared/api/generated/events/events";
import { isApiError } from "@/shared/api/http";
import { useQueryClient } from "@tanstack/react-query";
import { cn } from "@/shared/lib/cn";
import { formatDay } from "@/shared/lib/format";
import { Badge, Button, Card, EmptyState, ErrorState, Field, IconMark, Input, Page, PageHeader, Select, Skeleton, toast } from "@/shared/ui";
import { FORMAT_SUGGESTIONS, money, TYPE_LABELS } from "./labels";
import { groupEvents } from "./listGroups";
import { humanise } from "./logistics/shared";
import { SetupTab } from "./SetupTab";

const STORE = "events.list.collapsed";

function readCollapsed(): string[] {
  try {
    const parsed: unknown = JSON.parse(window.localStorage.getItem(STORE) ?? "[]");
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

/** Money with its currency; an odd currency code never breaks the page, and a zero or missing cost shows nothing. */
function cost(cents: number | null | undefined, currency: string | null | undefined): string {
  if (!cents) return "";
  try {
    return money(cents, currency || "USD");
  } catch {
    return `${currency} ${(cents / 100).toLocaleString()}`;
  }
}

function when(start: string | null | undefined, end: string | null | undefined): string {
  if (!start) return "No date yet";
  return end && end !== start ? `${formatDay(start)} to ${formatDay(end)}` : formatDay(start);
}

const plural = (n: number) => `${n} ${n === 1 ? "event" : "events"}`;

const TABS = [{ key: "events", label: "Events" }, { key: "setup", label: "Setup" }] as const;

/** The listing's tabs: the events themselves, and Setup (what is entered once for every event, such as the goodies inventory). The tab is in the address, so it can be linked. */
function PageTabs({ tab }: { tab: string }) {
  const [, setParams] = useSearchParams();
  const pick = (key: string) => setParams((prev) => { const next = new URLSearchParams(prev); if (key === "events") next.delete("tab"); else next.set("tab", key); return next; }, { replace: true });
  return (
    <div role="tablist" aria-label="Events page" className="flex flex-wrap gap-x-1 border-b border-line-subtle">
      {TABS.map((item) => (
        <button key={item.key} role="tab" data-tour={`events-tab-${item.key}`} aria-selected={tab === item.key} type="button" onClick={() => pick(item.key)} className={`whitespace-nowrap px-3 py-1.5 text-sm ${tab === item.key ? "border-b-2 border-brand font-medium text-fg" : "text-fg-muted"}`}>
          {item.label}
        </button>
      ))}
    </div>
  );
}

/** The Events page: the list of events, and the Setup tab beside it. */
export default function EventsPage() {
  const [params] = useSearchParams();
  return params.get("tab") === "setup" ? <SetupPage /> : <EventsList />;
}

function SetupPage() {
  return (
    <Page>
      <PageHeader icon={<IconMark><CalendarDays /></IconMark>} title="Events" description="Tradeshows, roundtables and webinars. Setup holds what is entered once for every event. Nothing here sends anything." />
      <div className="flex min-w-0 flex-col gap-4 px-4 py-4 md:px-6">
        <PageTabs tab="setup" />
        <SetupTab />
      </div>
    </Page>
  );
}

/** Every event, by stage. Anyone can read it; people with "Create and edit events" add one. */
function EventsList() {
  const queryClient = useQueryClient();
  const query = useListCrmEvents();
  const [name, setName] = useState("");
  const [type, setType] = useState("tradeshow");
  const [format, setFormat] = useState("");
  const [adding, setAdding] = useState(false);
  const [collapsed, setCollapsed] = useState<string[]>(readCollapsed);
  if (query.isLoading) return <Page><div className="px-4 py-4 md:px-6"><Skeleton className="h-96" /></div></Page>;
  if (query.error || !query.data) {
    return (
      <Page>
        <div className="px-4 py-4 md:px-6">
          <ErrorState title="Events didn't load" description="Nothing has been lost. Try again in a moment." action={<Button size="sm" variant="secondary" onClick={() => void query.refetch()}>Try again</Button>} />
        </div>
      </Page>
    );
  }
  const view = query.data;
  const groups = groupEvents(view.items);
  const remember = (next: string[]) => {
    setCollapsed(next);
    try { window.localStorage.setItem(STORE, JSON.stringify(next)); } catch { /* the fold is a nicety */ }
  };
  const toggle = (key: string) => remember(collapsed.includes(key) ? collapsed.filter((x) => x !== key) : [...collapsed, key]);
  const jump = (key: string) => {
    if (collapsed.includes(key)) remember(collapsed.filter((x) => x !== key));
    document.getElementById(`events-${key}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const add = async () => {
    try {
      await createCrmEvent({ name: name.trim(), type: type as "tradeshow", ...(format.trim() ? { format: format.trim() } : {}) });
      setFormat("");
      setName("");
      setAdding(false);
      await queryClient.invalidateQueries({ queryKey: getListCrmEventsQueryKey() });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "The event wasn't added.");
    }
  };
  return (
    <Page>
      <PageHeader
        icon={<IconMark><CalendarDays /></IconMark>}
        title="Events"
        meta={plural(view.items.length)}
        description="Tradeshows, roundtables and webinars: where each stands, what it costs and what's still to do. Nothing here sends anything."
        actions={view.can_edit ? <Button size="sm" variant="primary" data-tour="events-add" onClick={() => setAdding(true)}><Plus /> Add event</Button> : undefined}
      />
      <div className="flex min-w-0 flex-col gap-4 px-4 py-4 md:px-6">
        <PageTabs tab="events" />
        {adding ? (
          <Card className="flex flex-col gap-3 p-3 sm:max-w-md">
            <Field label="Event name"><Input placeholder="Event name" value={name} onChange={(event) => setName(event.target.value)} /></Field>
            <Field label="Type">
              <Select value={type} onChange={(event) => setType(event.target.value)}>
                {Object.entries(TYPE_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </Select>
            </Field>
            <Field label="Format (optional)" hint="Like Fireside chat or Dinner. It doesn't change the type.">
              <Input list="events-format-suggestions" maxLength={40} value={format} onChange={(event) => setFormat(event.target.value)} />
            </Field>
            <datalist id="events-format-suggestions">{FORMAT_SUGGESTIONS.map((label) => <option key={label} value={label} />)}</datalist>
            <div className="flex flex-col gap-2 sm:flex-row">
              <Button size="sm" variant="primary" className="w-full sm:w-auto" disabled={!name.trim()} onClick={add}>Add</Button>
              <Button size="sm" variant="secondary" className="w-full sm:w-auto" onClick={() => setAdding(false)}>Cancel</Button>
            </div>
          </Card>
        ) : null}
        {view.items.length === 0 ? (
          <EmptyState title="No events yet" description="Add the first event to start its checklist and approvals." />
        ) : (
          <>
            <nav aria-label="Event stages" data-tour="events-jump" className="sticky top-0 z-10 -mx-1 flex gap-1 overflow-x-auto bg-surface/95 px-1 py-2 backdrop-blur">
              {groups.map((group) => <Button key={group.key} size="sm" variant="ghost" className="shrink-0" onClick={() => jump(group.key)}>{group.title} ({group.items.length})</Button>)}
            </nav>
            <div className="flex flex-col gap-4" data-tour="events-list">
              {groups.map((group) => {
                const open = !collapsed.includes(group.key);
                const body = `events-${group.key}-body`;
                return (
                  <Card key={group.key} id={`events-${group.key}`} className="scroll-mt-16">
                    <h2>
                      <button type="button" aria-expanded={open} aria-controls={body} data-tour="events-group-header" onClick={() => toggle(group.key)} className="flex min-h-10 w-full items-center gap-2 px-4 py-2 text-left text-sm font-medium text-fg">
                        <ChevronDown aria-hidden className={cn("size-4 shrink-0 text-fg-muted transition-transform", !open && "-rotate-90")} />
                        <span className="min-w-0 break-words">{group.title}</span>
                        <span className="text-fg-muted">({group.items.length})</span>
                      </button>
                    </h2>
                    <ul id={body} hidden={!open} className="divide-y divide-line-subtle border-t border-line-subtle">
                      {group.items.map((item) => {
                        const place = item.city ?? item.location;
                        const typeLabel = item.type ? (TYPE_LABELS[item.type] ?? humanise(item.type)) : "";
                        const price = cost(item.expected_cost_cents, item.currency);
                        return (
                          <li key={item.id} className="flex min-w-0 flex-col gap-1 px-4 py-3">
                            <Link to={`/events/${item.id}`} className="min-w-0 break-words font-medium text-fg hover:underline">{item.name}</Link>
                            <p className="min-w-0 break-words text-xs text-fg-muted">{[place, when(item.date_start, item.date_end), item.organiser].filter(Boolean).join(" · ")}</p>
                            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-muted">
                              {typeLabel ? <Badge>{typeLabel}</Badge> : null}
                              {item.format && item.format !== typeLabel ? <Badge>{item.format}</Badge> : null}
                              {item.progress_total ? <span>{item.progress_done} of {item.progress_total} done</span> : null}
                              {price ? <span>{price}</span> : null}
                              {item.owner ? <span className="break-words">Owner: {item.owner.name}</span> : null}
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  </Card>
                );
              })}
            </div>
          </>
        )}
      </div>
    </Page>
  );
}
