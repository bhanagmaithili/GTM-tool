import { FileText, MessageSquare } from "lucide-react";

import { useGetZippyStatus } from "@/shared/api/generated/assistant/assistant";
import type { PageContext } from "@/shared/api/generated/model";
import { useInTeam } from "@/shared/session/me";
import { Button, Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger } from "@/shared/ui";
import { useZippy } from "./context";
import { ZippyMark } from "./ZippyMark";

export interface DocumentStarter {
  label: string;
  /** What Zippy is asked, with the record's details filled in. */
  request: string;
}

/** Zippy on a record: the starters for this page, documents to draft from it, or an open question. */
export function AskZippy({ page, documents = [] }: { page: PageContext; documents?: DocumentStarter[] }) {
  const zippy = useZippy();
  // Zippy reads the team's data, so the agency doesn't get it.
  const inTeam = useInTeam();
  const status = useGetZippyStatus({ page: page.type }, { query: { staleTime: 60_000, enabled: inTeam } });
  const starters = status.data?.starters ?? [];
  const off = status.data ? !status.data.available : false;
  if (!inTeam) return null;
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button size="sm" variant="secondary">
          <ZippyMark className="size-4" /> Zippy
        </Button>
      </MenuTrigger>
      <MenuContent align="end" className="w-64">
        {off ? <p className="px-2 py-1.5 text-xs text-fg-muted">{status.data?.reason}</p> : null}
        {starters.length ? <MenuLabel>Ask about this {page.type}</MenuLabel> : null}
        {starters.map((starter) => (
          <MenuItem key={starter.key} disabled={off} onSelect={() => zippy.ask({ playbook: starter.key, label: starter.label, shown: starter.ask, page, fresh: true })}>
            <span aria-hidden className="size-1.5 shrink-0 rounded-[1px] bg-brand" />
            {starter.label}
          </MenuItem>
        ))}
        {documents.length ? (
          <>
            <MenuSeparator />
            <MenuLabel>Draft a document</MenuLabel>
            {documents.map((document) => (
              <MenuItem key={document.label} disabled={off} onSelect={() => zippy.ask({ text: document.request, label: document.label, page, fresh: true })}>
                <FileText /> {document.label}
              </MenuItem>
            ))}
          </>
        ) : null}
        <MenuSeparator />
        <MenuItem
          onSelect={() => {
            zippy.openThread(null);
            zippy.setOpen(true);
          }}
        >
          <MessageSquare /> Ask something else
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}
