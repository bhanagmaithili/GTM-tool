import { useQueryClient } from "@tanstack/react-query";
import { Copy, KeyRound } from "lucide-react";
import { useState } from "react";

import { getGetFeedbackKeysQueryKey, useCreateFeedbackKey, useGetFeedbackKeys, useRevokeFeedbackKey } from "@/shared/api/generated/feedback/feedback";
import type { FeedbackKeyCreated, FeedbackKeyNewScope } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatRelative } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { Button, Dialog, Skeleton, Tag, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";

const SCOPES: { scope: FeedbackKeyNewScope; label: string; does: string }[] = [
  { scope: "build", label: "Build key", does: "For a Claude build session: read approved tasks and say how the work's going. It can't approve, or say anything's live." },
  { scope: "live", label: "Live key", does: "For whoever checks a deploy: mark what it carried as live, which emails whoever raised it. It can't build, and the server refuses a build it isn't running." },
];

function ShownOnce({ made, onClose }: { made: FeedbackKeyCreated; onClose: () => void }) {
  const copy = async () => {
    await navigator.clipboard.writeText(made.key).catch(() => undefined);
    toast.success("Key copied");
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={`New ${made.scope} key`}
      description="Copy it now and save it where the steps in docs/feedback-build-session.md say. It won't be shown again, and anything using the old key has stopped working."
      footer={
        <Button variant="primary" onClick={onClose}>
          Done
        </Button>
      }
    >
      <div className="flex items-center gap-2 rounded-md bg-surface-raised p-2">
        <code className="min-w-0 flex-1 break-all text-xs text-fg">{made.key}</code>
        <Button size="sm" onClick={() => void copy()}>
          <Copy aria-hidden /> Copy
        </Button>
      </div>
    </Dialog>
  );
}

/** Keys for the machines around the board, for approvers only. Each scope has one key at a time, and a key's shown only when it's made. */
export function FeedbackKeysCard() {
  const now = useNow();
  const queryClient = useQueryClient();
  const keys = useGetFeedbackKeys();
  const [made, setMade] = useState<FeedbackKeyCreated | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: getGetFeedbackKeysQueryKey() });
  const failed = (error: unknown) => toast.error(isApiError(error) ? error.message : "That didn't save");
  const create = useCreateFeedbackKey({
    mutation: {
      onSuccess: (key) => {
        setMade(key);
        return refresh();
      },
      onError: failed,
    },
  });
  const revoke = useRevokeFeedbackKey({
    mutation: {
      onSuccess: () => {
        toast.success("Key revoked");
        return refresh();
      },
      onError: failed,
    },
  });
  return (
    <SettingsCard title="Keys for build sessions and the deploy check" icon={<KeyRound aria-hidden className="size-4 text-fg-muted" />} description="Only approvers see these. Making one or revoking one goes in the access log.">
      {keys.isLoading ? <Skeleton className="m-4 h-16" /> : null}
      {keys.data
        ? SCOPES.map(({ scope, label, does }) => {
            const current = keys.data.find((key) => key.scope === scope && !key.revoked_at);
            return (
              <SettingRow
                key={scope}
                label={
                  <span className="flex flex-wrap items-center gap-2">
                    {label}
                    {current ? <Tag color="green">{`${current.prefix}…`}</Tag> : <Tag>None yet</Tag>}
                  </span>
                }
                description={
                  <>
                    {does}
                    {current ? ` Last used ${current.last_used_at ? formatRelative(current.last_used_at, now) : "never"}.` : ""}
                  </>
                }
              >
                <div className="flex flex-wrap gap-1.5">
                  <Button size="sm" disabled={create.isPending} onClick={() => create.mutate({ data: { scope } })}>
                    {current ? "Replace" : "Make a key"}
                  </Button>
                  {current ? (
                    <Button size="sm" variant="ghost" disabled={revoke.isPending} onClick={() => revoke.mutate({ keyId: current.id })}>
                      Revoke
                    </Button>
                  ) : null}
                </div>
              </SettingRow>
            );
          })
        : null}
      {made ? <ShownOnce made={made} onClose={() => setMade(null)} /> : null}
    </SettingsCard>
  );
}
