import { useQueryClient } from "@tanstack/react-query";
import { Plus, Share2 } from "lucide-react";
import { useState } from "react";

import { getGetShareKitQueryKey, getGetShareKitSummaryQueryKey, useChangeShareKitItem, useClickShareKitItem, useGetShareKit, usePostShareKitToChat } from "@/shared/api/generated/share-kit/share-kit";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, IconMark, Page, PageHeader, Skeleton, toast } from "@/shared/ui";
import { AddFromPieceDialog } from "./AddFromPieceDialog";
import { ChatSpaceField } from "./ChatSpaceField";
import { copyText, errorText } from "./kit";
import { ShareKitCard } from "./ShareKitCard";
import { TeamTally } from "./TeamTally";

/** The staff share kit: approved content with copy buttons and each person's own tracked link. Read-only for everyone but Marketing, who also add items, post to Chat and see the team counts. */
export function ShareKitPage() {
  const queryClient = useQueryClient();
  const me = useMe().data;
  const kit = useGetShareKit({ query: { staleTime: 30_000 } });
  const click = useClickShareKitItem();
  const change = useChangeShareKitItem();
  const chat = usePostShareKitToChat();
  const [adding, setAdding] = useState(false);
  const canEdit = kit.data?.can_edit ?? false;

  const refresh = () => {
    for (const key of [getGetShareKitQueryKey(), getGetShareKitSummaryQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
  };
  const copy = async (id: string, text: string, what: "text" | "link") => {
    if (!(await copyText(text))) return void toast.error("Your browser wouldn't copy. Select the text and copy it by hand.");
    toast.success(what === "link" ? "Your link is copied" : "Text copied");
    try {
      await click.mutateAsync({ itemId: id, data: { kind: "copy" } });
      refresh();
    } catch {
      /* the copy worked; the count is best effort */
    }
  };
  const run = async (action: () => Promise<unknown>, done: string, fallback: string) => {
    try {
      await action();
      toast.success(done);
      refresh();
    } catch (error) {
      toast.error(errorText(error, fallback));
    }
  };

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <Share2 />
          </IconMark>
        }
        title="Share kit"
        description="Approved posts you can share from your own profile. Copy the text and your own link, post it, then press I shared it."
        actions={
          canEdit ? (
            <Button size="sm" variant="primary" onClick={() => setAdding(true)}>
              <Plus /> Add from an approved piece
            </Button>
          ) : null
        }
      />
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        {canEdit ? (
          <>
            <TeamTally />
            <ChatSpaceField name={kit.data?.chat_space_name} isAdmin={Boolean(me?.is_admin)} />
          </>
        ) : null}
        {kit.isLoading ? (
          <Skeleton className="h-48" />
        ) : kit.error || !kit.data ? (
          <ErrorState title="Couldn't load the share kit" />
        ) : kit.data.items.length === 0 ? (
          <EmptyState title="Nothing to share yet" description="When Marketing approves a post for staff, it shows up here." />
        ) : (
          <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-border bg-surface">
            {kit.data.items.map((item) => (
              <ShareKitCard
                key={item.id}
                item={item}
                busy={click.isPending}
                onCopy={(what) => void copy(item.id, what === "link" ? (item.my_link ?? "") : `${item.text}${item.my_link ? `\n\n${item.my_link}` : ""}`, what)}
                onShared={() => void run(() => click.mutateAsync({ itemId: item.id, data: { kind: "shared" } }), "Thanks, counted", "That wasn't counted")}
              >
                {item.can_change && item.status === "live" ? (
                  <>
                    <Button size="sm" loading={chat.isPending} onClick={() => void run(() => chat.mutateAsync({ itemId: item.id, data: { again: Boolean(item.chat_posted_at) } }), "Posted to Chat", "It wasn't posted")}>
                      {item.chat_posted_at ? "Post to Chat again" : "Post to Chat"}
                    </Button>
                    <Button size="sm" onClick={() => void run(() => change.mutateAsync({ itemId: item.id, data: { status: "archived" } }), "Archived", "That wasn't archived")}>
                      Archive
                    </Button>
                  </>
                ) : null}
                {item.can_change && item.status === "archived" ? (
                  <Button size="sm" onClick={() => void run(() => change.mutateAsync({ itemId: item.id, data: { status: "live" } }), "Back in the kit", "That wasn't restored")}>
                    Put back
                  </Button>
                ) : null}
              </ShareKitCard>
            ))}
          </ul>
        )}
      </div>
      {adding ? <AddFromPieceDialog onClose={() => setAdding(false)} /> : null}
    </Page>
  );
}

export default ShareKitPage;
