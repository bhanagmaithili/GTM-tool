import { Linkedin, Plus, UserPlus, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { MeetingAttendee, MeetingDetail } from "@/shared/api/generated/model";
import { useListProspects } from "@/shared/api/generated/prospects/prospects";
import { linkDealContact } from "@/shared/api/legacy";
import type { MeetingAttendeeWrite } from "@/shared/api/legacyMeetings";
import { Avatar, Button, Input, Popover, PopoverContent, PopoverTrigger, Tag, toast } from "@/shared/ui";
import { ReachIcons } from "@/features/reach/ReachIcons";
import { Block } from "./BriefSections";
import { SeniorityTag } from "./MeetingBits";
import type { MeetingActions } from "./useMeetingActions";

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function toWrite(person: MeetingAttendee): MeetingAttendeeWrite {
  return {
    name: person.name,
    email: person.email,
    title: person.title,
    contact_id: person.prospect_id,
    role: person.organizer ? "organizer" : null,
    matched: Boolean(person.prospect_id),
    linkedin_url: person.linkedin_url,
  };
}

function Person({ person, onRemove }: { person: MeetingAttendee; onRemove?: () => void }) {
  const name = person.name ?? person.email ?? "Unknown";
  return (
    <li className="group/row flex items-center gap-3 px-3 py-2">
      <Avatar name={name} size="sm" />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-1.5">
          {person.prospect_id ? (
            <Link to={`/prospects/${person.prospect_id}`} className="text-sm font-medium text-fg hover:underline">
              {name}
            </Link>
          ) : (
            <span className="text-sm font-medium text-fg">{name}</span>
          )}
          <SeniorityTag seniority={person.seniority} />
          {person.organizer ? <Tag>Organizer</Tag> : null}
          {!person.internal && !person.prospect_id ? <Tag color="amber">Not in the CRM</Tag> : null}
        </div>
        <div className="truncate text-xs text-fg-muted">{[person.title ?? (person.internal ? null : "No title on record"), person.email].filter(Boolean).join(" · ")}</div>
      </div>
      {person.prospect_id && !person.internal ? (
        <ReachIcons person={{ id: person.prospect_id, name, email: person.email, phone: person.phone, linkedin_url: person.linkedin_url }} />
      ) : person.linkedin_url ? (
        <a href={person.linkedin_url} target="_blank" rel="noreferrer" aria-label={`${name} on LinkedIn`} className="text-fg-subtle hover:text-fg">
          <Linkedin className="size-4" />
        </a>
      ) : null}
      {onRemove ? (
        <Button size="icon" variant="ghost" aria-label={`Remove ${name}`} onClick={onRemove} className="opacity-60 group-hover/row:opacity-100">
          <X />
        </Button>
      ) : null}
    </li>
  );
}

interface Props {
  meeting: MeetingDetail;
  actions: MeetingActions;
  canEdit: boolean;
}

/** Who's in the room, with titles (they set the call level and the SQL credit), and the way to add the missing ones. */
export function MeetingAttendees({ meeting: m, actions, canEdit }: Props) {
  const [open, setOpen] = useState(false);
  const [email, setEmail] = useState("");
  const prospects = useListProspects({ account_id: m.account?.id, origin: "all", limit: 50 }, { query: { enabled: open && Boolean(m.account) } });
  const theirs = m.attendees.filter((person) => !person.internal);
  const ours = m.attendees.filter((person) => person.internal);
  const attending = new Set(m.attendees.map((person) => person.prospect_id).filter(Boolean));
  const emails = new Set(m.attendees.map((person) => person.email?.toLowerCase()).filter(Boolean));

  const write = async (next: MeetingAttendeeWrite[], done: string, linkContactId?: string) => {
    const ok = await actions.save(m.id, { attendees: next }, done, { attendees: m.attendees.map(toWrite) });
    if (ok && linkContactId && m.deal) {
      // The deal's buying group should include whoever turned up.
      await linkDealContact(m.deal.id, linkContactId, null).catch(() => toast.error("Added to the meeting, but not to the deal's stakeholders"));
    }
  };
  const remove = (person: MeetingAttendee) => void write(m.attendees.filter((other) => other !== person).map(toWrite), `${person.name ?? person.email} removed`);
  const addProspect = (id: string, name: string, title: string | null, mail: string | null) => {
    setOpen(false);
    void write([...m.attendees.map(toWrite), { contact_id: id, name, title, email: mail, matched: true }], `${name} added`, id);
  };
  const addEmail = () => {
    const value = email.trim().toLowerCase();
    if (!EMAIL.test(value) || emails.has(value)) return;
    setEmail("");
    void write([...m.attendees.map(toWrite), { email: value, matched: false }], `${value} added`);
  };
  const vip = theirs.find((person) => person.seniority === "exec" || person.seniority === "vp");

  return (
    <div className="flex flex-col gap-6 py-5">
      {vip && m.sdr ? (
        <p className="rounded-lg border border-accent/40 bg-accent-soft px-3 py-2 text-sm text-fg">
          {vip.name} ({vip.title}) is on the invite: held, this demo counts as a Direct SQL for {m.sdr.name}.
        </p>
      ) : null}
      <Block
        title="From their side"
        hint={`${theirs.length} ${theirs.length === 1 ? "person" : "people"}`}
        action={
          canEdit ? (
            <Popover open={open} onOpenChange={setOpen}>
              <PopoverTrigger asChild>
                <Button size="sm">
                  <UserPlus /> Add someone
                </Button>
              </PopoverTrigger>
              <PopoverContent align="end" className="w-[min(24rem,calc(100vw-2rem))] p-2">
                {m.account ? (
                  <ul className="max-h-60 overflow-y-auto">
                    {(prospects.data?.items ?? [])
                      .filter((p) => !attending.has(p.id))
                      .map((p) => (
                        <li key={p.id}>
                          <button type="button" onClick={() => addProspect(p.id, p.name, p.title ?? null, p.email ?? null)} className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-surface-overlay">
                            <span className="min-w-0 flex-1 truncate text-fg">{p.name}</span>
                            <span className="max-w-[50%] truncate text-xs text-fg-subtle">{p.title}</span>
                          </button>
                        </li>
                      ))}
                    {prospects.data && !prospects.data.items.some((p) => !attending.has(p.id)) ? <li className="px-2 py-2 text-sm text-fg-muted">Everyone on {m.account.name} is already here.</li> : null}
                  </ul>
                ) : (
                  <p className="px-2 py-2 text-sm text-fg-muted">Link the account to pick from its prospects.</p>
                )}
                <div className="mt-2 flex gap-1.5 border-t border-line pt-2">
                  <Input value={email} onChange={(e) => setEmail(e.target.value)} onKeyDown={(e) => e.key === "Enter" && addEmail()} placeholder="Or an email address" aria-label="Attendee email" className="flex-1" />
                  <Button size="sm" onClick={addEmail} disabled={!EMAIL.test(email.trim())}>
                    <Plus /> Add
                  </Button>
                </div>
              </PopoverContent>
            </Popover>
          ) : null
        }
      >
        {theirs.length ? (
          <ul className="divide-y divide-line-subtle rounded-lg border border-line">
            {theirs.map((person, index) => (
              <Person key={`${person.email ?? person.name}-${index}`} person={person} onRemove={canEdit ? () => remove(person) : undefined} />
            ))}
          </ul>
        ) : (
          <p className="text-sm text-fg-muted">Nobody from their side is on the invite yet.</p>
        )}
      </Block>
      {ours.length ? (
        <Block title="From Beacon">
          <ul className="divide-y divide-line-subtle rounded-lg border border-line">
            {ours.map((person, index) => (
              <Person key={`${person.email ?? person.name}-${index}`} person={person} />
            ))}
          </ul>
        </Block>
      ) : null}
    </div>
  );
}
