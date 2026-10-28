import { useQueryClient } from "@tanstack/react-query";
import { Archive, ArchiveRestore, Copy, MoreHorizontal, Pause, Play, Repeat, Settings2, UserPlus } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import type { SequenceDetail } from "@/shared/api/generated/model";
import {
  getGetSequenceDetailQueryKey,
  getListSequencesQueryKey,
  useCloneSequence,
  useSetSequenceStatus,
  useUpdateSequence,
} from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { Button, IconMark, InlineEdit, Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger, PageHeader, Tag, toast, Tooltip } from "@/shared/ui";
import { SEQUENCE_COLOR, people } from "./labels";
import { PublishDialog } from "./PublishDialog";
import type { DraftSteps } from "./useDraftSteps";

interface Props {
  detail: SequenceDetail;
  draft: DraftSteps;
  onEnroll: () => void;
  onSettings: () => void;
}

/** The sequence's name, state and main action: Publish while there's a draft, Add people once it's live. */
export function SequenceHeader({ detail, draft, onEnroll, onSettings }: Props) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [publishing, setPublishing] = useState(false);
  const store = (saved: SequenceDetail) => {
    queryClient.setQueryData(getGetSequenceDetailQueryKey(detail.id), saved);
    void queryClient.invalidateQueries({ queryKey: getListSequencesQueryKey() });
  };
  const failed = (fallback: string) => (error: unknown) => toast.error(isApiError(error) ? error.message : fallback);
  const rename = useUpdateSequence();
  const status = useSetSequenceStatus({ mutation: { onSuccess: store, onError: failed("That didn't change") } });
  const clone = useCloneSequence({
    mutation: {
      onSuccess: (copy) => {
        void queryClient.invalidateQueries({ queryKey: getListSequencesQueryKey() });
        toast.success(`Made a copy: ${copy.name}`, { description: "It's a draft of its own; change it and publish when ready." });
        navigate(`/sequences/${copy.id}`);
      },
      onError: failed("Couldn't copy it"),
    },
  });
  const setStatus = (next: "active" | "paused" | "archived", done: string) =>
    status.mutate({ sequenceId: detail.id, data: { status: next } }, { onSuccess: () => toast.success(done) });

  const live = detail.version !== null && detail.version !== undefined;
  const inProgress = (detail.people.active ?? 0) + (detail.people.paused ?? 0);
  const problems = draft.problems.flat().length;
  const archived = detail.status === "archived";

  return (
    <>
      <PageHeader
        icon={
          <IconMark>
            <Repeat />
          </IconMark>
        }
        eyebrow={
          <Link to="/sequences" className="hover:text-fg hover:underline">
            Sequences
          </Link>
        }
        title={
          detail.can_edit ? (
            <InlineEdit
              label="Sequence name"
              value={detail.name}
              onSave={(name) => rename.mutateAsync({ sequenceId: detail.id, data: { name: name?.trim() || detail.name } }).then(store)}
            />
          ) : (
            detail.name
          )
        }
        meta={
          <span className="inline-flex items-center gap-2">
            <Tag color={SEQUENCE_COLOR[detail.status] ?? "gray"} dot>
              {detail.status_label}
              {live && detail.status !== "draft" ? ` · v${detail.version}` : ""}
            </Tag>
            {inProgress ? <span>{people(inProgress)} in it</span> : null}
          </span>
        }
        description={detail.description || undefined}
        actions={
          <>
            {draft.editing ? (
              <Tooltip content={problems ? `${problems} thing${problems === 1 ? "" : "s"} to fix first` : live ? "New people get the new version" : "Make it live"}>
                <Button variant="primary" size="sm" onClick={() => setPublishing(true)}>
                  {live ? "Publish changes" : "Publish"}
                </Button>
              </Tooltip>
            ) : null}
            {detail.status === "active" ? (
              <Button variant={draft.editing ? "secondary" : "primary"} size="sm" onClick={onEnroll}>
                <UserPlus /> Add people
              </Button>
            ) : null}
            <Menu>
              <MenuTrigger asChild>
                <Button size="icon" variant="ghost" aria-label="More actions for this sequence">
                  <MoreHorizontal />
                </Button>
              </MenuTrigger>
              <MenuContent>
                {detail.can_edit && detail.status === "active" ? (
                  <MenuItem onSelect={() => setStatus("paused", "Paused: no emails go out from it until you resume")}>
                    <Pause /> Pause for everyone
                  </MenuItem>
                ) : null}
                {detail.can_edit && detail.status === "paused" && live ? (
                  <MenuItem onSelect={() => setStatus("active", "Resumed: due emails go out in their next sending hours")}>
                    <Play /> Resume
                  </MenuItem>
                ) : null}
                <MenuItem onSelect={() => clone.mutate({ sequenceId: detail.id })}>
                  <Copy /> Duplicate
                </MenuItem>
                {detail.can_edit ? (
                  <MenuItem onSelect={onSettings}>
                    <Settings2 /> Settings
                  </MenuItem>
                ) : null}
                {detail.can_edit ? <MenuSeparator /> : null}
                {detail.can_edit && !archived ? (
                  <MenuItem onSelect={() => setStatus("archived", "Archived: it's off the list and its emails stop")}>
                    <Archive /> Archive
                  </MenuItem>
                ) : null}
                {detail.can_edit && archived ? (
                  <MenuItem onSelect={() => setStatus(live ? "active" : "paused", "Back on the list")}>
                    <ArchiveRestore /> Restore
                  </MenuItem>
                ) : null}
              </MenuContent>
            </Menu>
          </>
        }
      />
      {publishing ? <PublishDialog detail={detail} draft={draft} onClose={() => setPublishing(false)} /> : null}
    </>
  );
}
