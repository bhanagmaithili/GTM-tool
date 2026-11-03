import { useQueryClient } from "@tanstack/react-query";
import { FlaskConical } from "lucide-react";
import { useRef, useState } from "react";

import { addLinkedinWatchTestPosts, archiveLinkedinWatchTestData, getGetLinkedinWatchListQueryKey, sendLinkedinWatchTestDigest } from "@/shared/api/generated/linkedin-watch/linkedin-watch";
import type { WatchList, WatchResults } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Badge, Button, toast } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

/** Test mode for the LinkedIn flow (spec 47.9): put a known set of posts through the real sorting and routing, then take them away in one click. */
export function TestModeCard({ view }: { view: WatchList }) {
  const queryClient = useQueryClient();
  const file = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const run = async (work: () => Promise<string>) => {
    setBusy(true);
    try {
      toast.success(await work());
      await queryClient.invalidateQueries({ queryKey: getGetLinkedinWatchListQueryKey() });
    } catch (error) {
      toast.error(error instanceof SyntaxError ? "That file isn't the JSON a test set is written in" : isApiError(error) ? error.message : "That didn't work");
    } finally {
      setBusy(false);
    }
  };
  const upload = (chosen: File | undefined) => {
    if (!chosen) return;
    void run(async () => {
      const body = JSON.parse(await chosen.text()) as WatchResults;
      const taken = await addLinkedinWatchTestPosts({ ...body, test: true });
      return `Added ${taken.new_posts} test post${taken.new_posts === 1 ? "" : "s"}`;
    });
    if (file.current) file.current.value = "";
  };
  const nothing = view.test_posts === 0 && view.test_items === 0;
  return (
    <SettingsCard
      title="Test mode"
      tour="linkedin-watch-test"
      icon={<FlaskConical aria-hidden className="size-4 text-fg-muted" />}
      status={<Badge tone={nothing ? "neutral" : "warning"}>{`${view.test_posts} test post${view.test_posts === 1 ? "" : "s"}, ${view.test_items} open`}</Badge>}
      description="Add a set of posts as if a watched profile had commented on them. They go through the real sorting and routing, but they're marked, kept out of everyone's real lists, the weekly digest and alerts, and one click puts them all away. Nothing is deleted."
      actions={
        <div className="flex flex-wrap gap-2">
          <input ref={file} type="file" accept="application/json,.json" aria-label="Test posts file" className="hidden" onChange={(event) => upload(event.target.files?.[0])} />
          <Button size="sm" variant="secondary" disabled={busy} onClick={() => file.current?.click()}>
            Add test posts
          </Button>
          <Button size="sm" variant="secondary" disabled={busy} onClick={() => void run(async () => `Test digest queued for ${(await sendLinkedinWatchTestDigest()).queued === 1 ? "Rakesh" : "nobody: the rule is off"}`)}>
            Send test digest to Rakesh
          </Button>
          <Button size="sm" variant="secondary" disabled={busy || nothing} onClick={() => void run(async () => { const done = await archiveLinkedinWatchTestData(); return `Put away ${done.posts} post${done.posts === 1 ? "" : "s"} and ${done.items} item${done.items === 1 ? "" : "s"}`; })}>
            Archive test data
          </Button>
        </div>
      }
    >
      <p className="px-4 py-3 text-xs text-fg-muted">
        The file is JSON: the watched profile's address, then its posts, as Watchtower reports them (post_url, post_author_name, post_author_url, post_author_company, post_text_snippet, competitor_comment_snippet).
      </p>
    </SettingsCard>
  );
}
