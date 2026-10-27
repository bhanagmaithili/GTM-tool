import { useMutation } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { RecordPicker, type PickedRecord } from "@/features/tasks/RecordPicker";
import type { MeRead, MeetingOptions, TeamMember } from "@/shared/api/generated/model";
import { useListProspects } from "@/shared/api/generated/prospects/prospects";
import { createMeeting, updateMeeting, type MeetingAttendeeWrite } from "@/shared/api/legacyMeetings";
import { Button, Dialog, Field, Input, Select, toast } from "@/shared/ui";
import { toLocalInput } from "./meetingTime";
import { errorText, useRefreshMeetings } from "./useMeetingActions";

interface Props {
  team: TeamMember[] | undefined;
  me: MeRead | undefined;
  options: MeetingOptions | undefined;
  onClose: () => void;
}

function nextHour(): Date {
  const at = new Date();
  at.setHours(at.getHours() + 1, 0, 0, 0);
  return at;
}

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/** Log a meeting the calendar didn't bring in: who it's with, when, and the link to join. */
export function NewMeetingDialog({ team, me, options, onClose }: Props) {
  const navigate = useNavigate();
  const refresh = useRefreshMeetings();
  const [title, setTitle] = useState("");
  const [account, setAccount] = useState<PickedRecord | null>(null);
  const [deal, setDeal] = useState<PickedRecord | null>(null);
  const [type, setType] = useState(options?.types[0]?.value ?? "discovery");
  const [when, setWhen] = useState(toLocalInput(nextHour()));
  const [owner, setOwner] = useState(me?.id ?? "");
  const [link, setLink] = useState("");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [guests, setGuests] = useState<string[]>([]);
  const [guest, setGuest] = useState("");
  const [touched, setTouched] = useState(false);
  const people = useListProspects({ account_id: account?.id, origin: "all", limit: 50 }, { query: { enabled: Boolean(account) } });

  const attendees: MeetingAttendeeWrite[] = [
    ...(people.data?.items ?? []).filter((p) => picked.has(p.id)).map((p) => ({ contact_id: p.id, name: p.name, title: p.title, email: p.email, matched: true })),
    ...guests.map((email) => ({ email, name: null, matched: false })),
  ];
  const create = useMutation({
    mutationFn: async () => {
      const created = await createMeeting({
        title: title.trim(),
        company_id: account?.id ?? null,
        deal_id: deal?.id ?? null,
        owner_user_id: owner || null,
        meeting_type: type,
        scheduled_at: when ? new Date(when).toISOString() : null,
        attendees,
      });
      if (link.trim()) await updateMeeting(created.id, { meeting_url: link.trim() });
      return created;
    },
    onSuccess: (created) => {
      refresh(created.id);
      toast.success("Meeting added");
      onClose();
      navigate(`/meetings/${created.id}`);
    },
    onError: (error) => toast.error(errorText(error, "The meeting wasn't added")),
  });

  const addGuest = () => {
    const email = guest.trim().toLowerCase();
    if (!EMAIL.test(email) || guests.includes(email)) return;
    setGuests([...guests, email]);
    setGuest("");
  };
  const toggle = (id: string) => setPicked((current) => (current.has(id) ? new Set([...current].filter((x) => x !== id)) : new Set([...current, id])));
  const titleMissing = touched && !title.trim();

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title="New meeting"
      description="Meetings on Google Calendar or tl;dv come in on their own; add the ones that don't."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button
            variant="primary"
            loading={create.isPending}
            onClick={() => {
              setTouched(true);
              if (title.trim()) create.mutate();
            }}
          >
            Add meeting
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Title" error={titleMissing ? "Give the meeting a title" : undefined}>
          <Input autoFocus value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Acme <> Beacon | Discovery" aria-invalid={titleMissing || undefined} />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Account">
            <RecordPicker
              types={["company"]}
              placeholder="Pick the account"
              value={account}
              onChange={(next) => {
                setAccount(next);
                setDeal(null);
                setPicked(new Set());
              }}
            />
          </Field>
          <Field label="Deal">
            <RecordPicker types={["deal"]} accountId={account?.id} placeholder={account ? "Pick a deal (optional)" : "Pick the account first"} value={deal} onChange={setDeal} />
          </Field>
          <Field label="When">
            <Input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} />
          </Field>
          <Field label="Type">
            <Select value={type} onChange={(e) => setType(e.target.value)}>
              {(options?.types ?? []).map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Rep">
            <Select value={owner} onChange={(e) => setOwner(e.target.value)}>
              <option value="">Nobody yet</option>
              {(team ?? []).map((member) => (
                <option key={member.id} value={member.id}>
                  {member.id === me?.id ? `${member.name} (you)` : member.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Link to join">
            <Input type="url" value={link} onChange={(e) => setLink(e.target.value)} placeholder="https://meet.google.com/…" />
          </Field>
        </div>
        <Field label="Who's coming from their side">
          <div className="flex flex-col gap-2">
            {account ? (
              people.data?.items.length ? (
                <ul className="flex max-h-40 flex-col gap-1 overflow-y-auto rounded-md border border-line p-2">
                  {people.data.items.map((person) => (
                    <li key={person.id}>
                      <label className="flex cursor-pointer items-center gap-2 text-sm">
                        <input type="checkbox" checked={picked.has(person.id)} onChange={() => toggle(person.id)} className="accent-accent" />
                        <span className="text-fg">{person.name}</span>
                        <span className="truncate text-xs text-fg-muted">{person.title}</span>
                      </label>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-fg-muted">{people.isLoading ? "Loading their people…" : "No prospects on this account yet: add their emails below."}</p>
              )
            ) : (
              <p className="text-xs text-fg-muted">Pick the account to choose from its prospects, or add emails below.</p>
            )}
            {guests.length ? (
              <div className="flex flex-wrap gap-1.5">
                {guests.map((email) => (
                  <span key={email} className="inline-flex items-center gap-1 rounded-full border border-line px-2 py-0.5 text-xs">
                    {email}
                    <button type="button" aria-label={`Remove ${email}`} onClick={() => setGuests(guests.filter((g) => g !== email))}>
                      <X className="size-3" />
                    </button>
                  </span>
                ))}
              </div>
            ) : null}
            <div className="flex gap-1.5">
              <Input value={guest} onChange={(e) => setGuest(e.target.value)} onKeyDown={(e) => e.key === "Enter" && (e.preventDefault(), addGuest())} placeholder="someone@theircompany.com" className="flex-1" aria-label="Add an attendee by email" />
              <Button size="sm" onClick={addGuest} disabled={!EMAIL.test(guest.trim())}>
                <Plus /> Add
              </Button>
            </div>
            {!attendees.some((a) => a.email) ? <p className="text-xs text-warning">With nobody from their side, it's saved as an internal meeting and kept off the client lists.</p> : null}
          </div>
        </Field>
      </div>
    </Dialog>
  );
}
