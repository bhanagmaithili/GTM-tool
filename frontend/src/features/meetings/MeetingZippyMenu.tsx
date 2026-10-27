import { Sparkles } from "lucide-react";

import { useZippy } from "@/app/shell/legacy";
import type { MeetingDetail, MeetingOptions } from "@/shared/api/generated/model";
import { formatDay } from "@/shared/lib/format";
import { labelOf } from "@/shared/lib/picklists";
import { Button, Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger } from "@/shared/ui";

/** "Create with Zippy": minutes, a PoC kick-off or a proposal, started from the meeting's facts. */
export function MeetingZippyMenu({ meeting: m, options }: { meeting: MeetingDetail; options: MeetingOptions | undefined }) {
  const { setOpen, setActiveConversationId, setPendingMessage } = useZippy();
  const documents = options?.zippy_documents ?? [];
  if (!documents.length) return null;
  const people = m.attendees.filter((a) => !a.internal).map((a) => [a.name ?? a.email, a.title].filter(Boolean).join(", "));
  const start = (template: string) => {
    const request = template
      .replace(/\{account\}/g, m.account?.name ?? "the account")
      .replace(/\{date\}/g, m.scheduled_at ? formatDay(m.scheduled_at) : "the meeting date")
      .replace(/\{type\}/g, (labelOf(options?.types, m.type) ?? m.type ?? "").toLowerCase() || "client")
      .replace(/\{attendees\}/g, people.join("; ") || "not recorded");
    // A fresh conversation, so the request isn't buried in an unrelated thread.
    setActiveConversationId(null);
    setPendingMessage(request);
    setOpen(true);
  };
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button size="sm" variant="secondary">
          <Sparkles /> Create with Zippy
        </Button>
      </MenuTrigger>
      <MenuContent>
        <MenuLabel>Draft from this meeting</MenuLabel>
        {documents.map((document) => (
          <MenuItem key={document.value} onSelect={() => start(document.hint ?? document.label)}>
            {document.label}
          </MenuItem>
        ))}
      </MenuContent>
    </Menu>
  );
}
