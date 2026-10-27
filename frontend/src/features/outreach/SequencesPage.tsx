import { useQueryClient } from "@tanstack/react-query";
import { Linkedin, ListOrdered, Mail, MoreHorizontal, Pencil, Phone, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { getListSequencesQueryKey, useGetSequence, useListSequences } from "@/shared/api/generated/outreach/outreach";
import type { SequenceSummary } from "@/shared/api/generated/model";
import { deleteSequence } from "@/shared/api/legacyOutreach";
import { formatRelative } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { Button, EmptyState, ErrorState, IconMark, Menu, MenuContent, MenuItem, MenuTrigger, Page, PageHeader, Skeleton, Tag, toast, Tooltip } from "@/shared/ui";
import { SequenceBuilder } from "./SequenceBuilder";

const ICONS = { email: Mail, call: Phone, linkedin: Linkedin } as const;

function Channels({ channels }: { channels: string[] }) {
  return (
    <span className="flex items-center gap-1 text-fg-muted" aria-label={channels.join(", ")}>
      {channels.map((channel, index) => {
        const Icon = ICONS[channel as keyof typeof ICONS] ?? Mail;
        return <Icon key={index} aria-hidden className="size-3.5" />;
      })}
    </span>
  );
}

function Editor({ id, onClose }: { id: string | "new"; onClose: () => void }) {
  const detail = useGetSequence(id === "new" ? "" : id, { query: { enabled: id !== "new" } });
  if (id !== "new" && !detail.data) return null;
  return <SequenceBuilder sequence={id === "new" ? null : (detail.data ?? null)} onClose={onClose} />;
}

/** The team's reusable cadences: who built them, how many steps, and how many prospects are running them. */
export function SequencesPage() {
  const now = useNow();
  const queryClient = useQueryClient();
  const sequences = useListSequences();
  const [editing, setEditing] = useState<string | "new" | null>(null);

  const remove = async (sequence: SequenceSummary) => {
    if (!window.confirm(`Delete ${sequence.name}? Sequences anyone was ever enrolled in can't be deleted.`)) return;
    try {
      await deleteSequence(sequence.id);
      void queryClient.invalidateQueries({ queryKey: getListSequencesQueryKey() });
      toast.success("Sequence deleted");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The sequence wasn't deleted");
    }
  };

  const rows = sequences.data ?? [];
  const groups = [
    { title: "Yours", items: rows.filter((s) => s.can_edit) },
    { title: "From the team", items: rows.filter((s) => !s.can_edit) },
  ].filter((group) => group.items.length);

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <ListOrdered />
          </IconMark>
        }
        title="Sequences"
        meta={sequences.data ? String(rows.length) : undefined}
        description="Add a prospect from their page; each step then lands in Tasks when it's due."
        actions={
          <Button variant="primary" size="sm" onClick={() => setEditing("new")}>
            <Plus /> New sequence
          </Button>
        }
      />
      <div className="flex flex-col gap-6 px-4 py-5 md:px-6">
        {sequences.isLoading ? (
          <Skeleton className="h-40" />
        ) : sequences.error ? (
          <ErrorState title="Sequences didn't load" action={<Button onClick={() => void sequences.refetch()}>Retry</Button>} />
        ) : !rows.length ? (
          <EmptyState
            title="No sequences yet"
            description="Build one cadence (say, email, call two days later, then a LinkedIn touch) and the whole team can use it."
            action={<Button onClick={() => setEditing("new")}>New sequence</Button>}
          />
        ) : (
          groups.map((group) => (
            <section key={group.title} className="flex flex-col gap-2">
              <h2 className="text-sm font-semibold text-fg">{group.title}</h2>
              <ul className="divide-y divide-line-subtle rounded-lg border border-line">
                {group.items.map((sequence) => (
                  <li key={sequence.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3">
                    <button
                      type="button"
                      disabled={!sequence.can_edit}
                      onClick={() => setEditing(sequence.id)}
                      className="min-w-0 flex-1 basis-56 text-left font-medium text-fg enabled:hover:underline"
                    >
                      {sequence.name}
                    </button>
                    <span className="flex items-center gap-2 text-sm text-fg-muted">
                      {sequence.step_count} {sequence.step_count === 1 ? "step" : "steps"} <Channels channels={sequence.channels} />
                    </span>
                    <Tooltip content={`${sequence.total_enrollments} enrolled since it was built`}>
                      <span className="text-sm text-fg-muted tabular-nums">{sequence.active_enrollments} running</span>
                    </Tooltip>
                    <Tag color={sequence.shared ? "blue" : "gray"}>{sequence.shared ? "Team" : "Private"}</Tag>
                    <span className="w-36 truncate text-sm text-fg-muted">{sequence.owner?.name ?? "Unknown owner"}</span>
                    <span className="w-24 text-xs text-fg-subtle">{formatRelative(sequence.updated_at, now)}</span>
                    {sequence.can_edit ? (
                      <Menu>
                        <MenuTrigger asChild>
                          <Button size="icon" variant="ghost" aria-label={`More actions for ${sequence.name}`}>
                            <MoreHorizontal />
                          </Button>
                        </MenuTrigger>
                        <MenuContent>
                          <MenuItem onSelect={() => setEditing(sequence.id)}>
                            <Pencil /> Edit
                          </MenuItem>
                          <MenuItem className="text-danger" disabled={sequence.total_enrollments > 0} onSelect={() => void remove(sequence)}>
                            <Trash2 /> {sequence.total_enrollments > 0 ? "Can't delete: it has been used" : "Delete"}
                          </MenuItem>
                        </MenuContent>
                      </Menu>
                    ) : (
                      <span className="w-7" />
                    )}
                  </li>
                ))}
              </ul>
            </section>
          ))
        )}
      </div>
      {editing ? <Editor id={editing} onClose={() => setEditing(null)} /> : null}
    </Page>
  );
}

export default SequencesPage;
