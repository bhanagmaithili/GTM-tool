import { useQueryClient } from "@tanstack/react-query";
import { MessagesSquare } from "lucide-react";
import { useEffect, useState } from "react";

import { getGetFeedbackAccessQueryKey, getGetFeedbackSummaryQueryKey, useGetFeedbackAccess, useSaveFeedbackAccess } from "@/shared/api/generated/feedback/feedback";
import type { FeedbackAccessBody } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { EmptyState, ErrorState, Input, Skeleton, toast } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";
import { parseEmailList } from "./notifications/ruleDraft";

const LISTS: { key: keyof FeedbackAccessBody; label: string; description: string }[] = [
  { key: "approvers", label: "Approvers", description: "Nothing goes to development without one of them. They can do everything below too, and only they can change this page." },
  { key: "reviewers", label: "Reviewers", description: "Move tasks to the roadmap or ask for them to be fixed, ignore them or mark duplicates. Their comments steer the work until it's approved." },
  { key: "viewers", label: "Can see", description: "See the board and comment. They don't move anything, and their comments don't steer the work." },
];

function asText(values: string[] | undefined): string {
  return (values ?? []).join(", ");
}

/** Who can use the Feedback board. Everyone has to be admin-level, and a change here doesn't touch who the notification rules tell. */
export function FeedbackAccessSection(_props: SectionProps) {
  const queryClient = useQueryClient();
  const query = useGetFeedbackAccess({ query: { retry: false } });
  const saved = query.data;
  const [draft, setDraft] = useState<Record<string, string>>({});
  useEffect(() => {
    if (saved) setDraft({ approvers: asText(saved.approvers), reviewers: asText(saved.reviewers), viewers: asText(saved.viewers) });
  }, [saved]);
  const save = useSaveFeedbackAccess({
    mutation: {
      onSuccess: (view) => {
        queryClient.setQueryData(getGetFeedbackAccessQueryKey(), view);
        toast.success("Saved");
        return queryClient.invalidateQueries({ queryKey: getGetFeedbackSummaryQueryKey() });
      },
      onError: (error) => toast.error(isApiError(error) ? error.message : "That didn't save"),
    },
  });
  if (query.isLoading) return <Skeleton className="h-48" />;
  if (query.isError) {
    if (isApiError(query.error) && query.error.status === 403) return <EmptyState icon={MessagesSquare} title="You aren't named on the Feedback board" description="An approver can add you here." />;
    return <ErrorState title="Couldn't load this" />;
  }
  if (!saved) return null;
  const dirty = LISTS.some((list) => (draft[list.key] ?? "") !== asText(saved[list.key]));
  const body = { approvers: parseEmailList(draft.approvers ?? ""), reviewers: parseEmailList(draft.reviewers ?? ""), viewers: parseEmailList(draft.viewers ?? "") };
  return (
    <SettingsCard
      title="Who can use the Feedback board"
      icon={<MessagesSquare aria-hidden className="size-4 text-fg-muted" />}
      description="By email, each an active admin-level person. Who hears about new feedback is a separate rule, in Notifications."
      save={saved.can_edit ? { dirty, saving: save.isPending, onSave: () => save.mutate({ data: body }), onDiscard: () => setDraft({ approvers: asText(saved.approvers), reviewers: asText(saved.reviewers), viewers: asText(saved.viewers) }), label: "Save who can use it" } : undefined}
      readOnlyNote={saved.can_edit ? "Each change goes in the access log." : "Only an approver can change this."}
    >
      {LISTS.map((list) => (
        <SettingRow key={list.key} label={list.label} description={list.description} stacked>
          <Input aria-label={list.label} value={draft[list.key] ?? ""} disabled={!saved.can_edit} onChange={(event) => setDraft({ ...draft, [list.key]: event.target.value })} />
        </SettingRow>
      ))}
    </SettingsCard>
  );
}
