import { Eye, EyeOff } from "lucide-react";

import { ignoreMeeting, stopIgnoringMeeting } from "@/shared/api/generated/meetings/meetings";
import type { IgnoreMeetingInSpan, MeetingHidden } from "@/shared/api/generated/model";
import { formatDate } from "@/shared/lib/format";
import { Button, Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger, Tag, toast, Tooltip } from "@/shared/ui";
import { errorText, useRefreshMeetings } from "./useMeetingActions";

const SPANS: { span: IgnoreMeetingInSpan; label: string; done: string }[] = [
  { span: "one", label: "Just this one", done: "Meeting ignored" },
  { span: "days_30", label: "All repeats for 30 days", done: "Repeats ignored for 30 days" },
  { span: "days_60", label: "All repeats for 60 days", done: "Repeats ignored for 60 days" },
  { span: "forever", label: "All repeats, forever", done: "Repeats ignored for good" },
];

/** The choices, to sit in any menu: My day's rows keep them behind their ⋯. */
export function IgnoreMeetingItems({ meetingId, named = false }: { meetingId: string; named?: boolean }) {
  const refresh = useRefreshMeetings();
  const undo = () =>
    void stopIgnoringMeeting(meetingId)
      .then(() => refresh(meetingId))
      .catch((error: unknown) => toast.error(errorText(error, "That meeting is still ignored")));
  const ignore = async (span: IgnoreMeetingInSpan, done: string) => {
    try {
      await ignoreMeeting(meetingId, { span });
      refresh(meetingId);
      toast.success(done, { action: { label: "Undo", onClick: undo } });
    } catch (error) {
      toast.error(errorText(error, "That meeting wasn't ignored"));
    }
  };
  return (
    <>
      <MenuLabel>Not sales work? It stays in the account's history.</MenuLabel>
      <MenuSeparator />
      {SPANS.map(({ span, label, done }) => (
        <MenuItem key={span} onSelect={() => void ignore(span, done)}>
          {named ? `Ignore ${label.toLowerCase()}` : label}
        </MenuItem>
      ))}
    </>
  );
}

/** For a recurring customer or partner call: it stops asking anything of anyone, and stays in the account's history. */
export function IgnoreMeeting({ meetingId }: { meetingId: string }) {
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button size="sm" variant="ghost">
          <EyeOff /> Ignore
        </Button>
      </MenuTrigger>
      <MenuContent align="end">
        <IgnoreMeetingItems meetingId={meetingId} />
      </MenuContent>
    </Menu>
  );
}

export function StopIgnoring({ meetingId }: { meetingId: string }) {
  const refresh = useRefreshMeetings();
  const stop = async () => {
    try {
      await stopIgnoringMeeting(meetingId);
      refresh(meetingId);
      toast.success("Back on the lists");
    } catch (error) {
      toast.error(errorText(error, "That meeting is still ignored"));
    }
  };
  return (
    <Button size="sm" variant="ghost" onClick={() => void stop()}>
      <Eye /> Stop ignoring
    </Button>
  );
}

function hiddenLabel(hidden: MeetingHidden): string {
  if (hidden.kind === "customer") return "Customer call";
  if (hidden.kind === "internal") return "Internal";
  if (hidden.kind === "no_account") return "Needs an account";
  if (hidden.kind === "many_companies") return "Several companies";
  if (hidden.just_this_one) return "Ignored";
  return hidden.until ? `Ignored until ${formatDate(hidden.until)}` : "Ignored for good";
}

function hiddenWhy(hidden: MeetingHidden): string {
  if (hidden.kind === "customer") return "On a customer's account, so it's delivery rather than a sale. Opening a new deal brings their other meetings back.";
  if (hidden.kind === "internal") return "Nobody outside Beacon is on the invite, so it asks nothing of anyone.";
  if (hidden.kind === "no_account") return "It has no account or deal, so there's nowhere for a brief or credit to go. Link it to count it.";
  if (hidden.kind === "many_companies") return "Three or more outside companies, which usually means an event. Link it if it's really one account's meeting.";
  const when = hidden.at ? ` on ${formatDate(hidden.at)}` : "";
  return `${hidden.by ? `${hidden.by.name} ignored this` : "Ignored"}${when}. It asks nothing of anyone until it's brought back.`;
}

export function HiddenTag({ hidden }: { hidden: MeetingHidden }) {
  return (
    <Tooltip content={hiddenWhy(hidden)}>
      <span>
        <Tag>{hiddenLabel(hidden)}</Tag>
      </span>
    </Tooltip>
  );
}
