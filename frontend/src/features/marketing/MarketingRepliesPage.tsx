import { useQueryClient } from "@tanstack/react-query";
import { Check, FileUp, MessageSquareReply } from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router-dom";

import {
  getListMarketingSignalsQueryKey,
  getMarketingSignalStatsQueryKey,
  useListMarketingSignals,
  useMarkMarketingSignalActed,
  useMarketingSignalStats,
  useUploadNewsletterReplies,
} from "@/shared/api/generated/intent/intent";
import type { ReplyUploadResult } from "@/shared/api/generated/model";
import { formatNumber, formatRelative } from "@/shared/lib/format";
import { RecotapUploadCard } from "./RecotapUploadCard";
import { Button, Card, CardBody, CardHeader, EmptyState, ErrorState, IconMark, Page, PageHeader, Skeleton, Tag, toast } from "@/shared/ui";

import { ReplyOwnerRow } from "./ReplyOwnerRow";

const asUpload = (file: File) => file as unknown as string;
const DAYS = 30;

/** One row of GET /intent/marketing-signals (the API types each as a loose object). */
interface Reply {
  id: string;
  type: string;
  matched: boolean;
  domain: string | null;
  company: string | null;
  person: string | null;
  detail: string | null;
  campaign: string | null;
  date: string | null;
  acted_on_at: string | null;
}

function Count({ label, value, hint }: { label: string; value: number | undefined; hint: string }) {
  return (
    <div className="rounded-lg border border-border bg-surface p-4">
      <div className="text-sm text-fg-muted">{label}</div>
      <div className="mt-1 text-2xl font-semibold tabular-nums">{value === undefined ? "–" : formatNumber(value)}</div>
      <div className="mt-1 text-xs text-fg-muted">{hint}</div>
    </div>
  );
}

function Summary({ result }: { result: ReplyUploadResult }) {
  if (result.disabled) return <p className="text-sm text-warning">Marketing signals are switched off, so nothing was kept. An admin turns them on in Settings > Workspace > Agents > Intent tracking > Marketing signals.</p>;
  return (
    <div className="flex flex-col gap-2 text-sm">
      <p className="font-medium text-fg">
        {result.dry_run ? "Check: " : "Done: "}
        {formatNumber(result.rows)} rows. {formatNumber(result.stored ?? 0)} {result.dry_run ? "would be kept" : "kept"}, {formatNumber(result.duplicates ?? 0)} already there,{" "}
        {formatNumber(result.no_account ?? 0)} with no account, {formatNumber(result.bad ?? 0)} refused.
        {!result.dry_run ? ` ${formatNumber(result.tasks ?? 0)} tasks made on My day.` : ""}
      </p>
      {result.notes?.length ? (
        <ul className="list-disc pl-5 text-fg-muted">
          {result.notes.map((note) => (
            <li key={`${note.row}-${note.reason}`}>
              Row {note.row}: {note.reason}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

/** Newsletter replies: upload a CSV (check first), then follow each reply up and mark it acted on. */
export function MarketingRepliesPage() {
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ReplyUploadResult | null>(null);
  const stats = useMarketingSignalStats({ days: DAYS });
  const signals = useListMarketingSignals({ limit: 50 });
  const upload = useUploadNewsletterReplies();
  const acted = useMarkMarketingSignalActed();
  const replies = ((signals.data ?? []) as unknown as Reply[]).filter((signal) => signal.type === "newsletter_reply" && signal.matched);

  const refresh = () => {
    for (const key of [getListMarketingSignalsQueryKey(), getMarketingSignalStatsQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
    void queryClient.invalidateQueries({ queryKey: ["/api/v2/tasks/queue"] });
  };
  const send = async (dryRun: boolean) => {
    if (!file) return;
    try {
      const done = await upload.mutateAsync({ data: { file: asUpload(file) }, params: { dry_run: dryRun } });
      setResult(done);
      if (!dryRun && !done.disabled) {
        toast.success("Replies added");
        setFile(null);
        if (input.current) input.current.value = "";
        refresh();
      }
    } catch {
      toast.error("Couldn't read that file. Use a CSV with email, reply and date columns.");
    }
  };
  const markActed = async (id: string) => {
    try {
      await acted.mutateAsync({ signalId: id });
      toast.success("Marked as acted on");
      refresh();
    } catch {
      toast.error("Couldn't mark it. Try again.");
    }
  };

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <MessageSquareReply />
          </IconMark>
        }
        title="Newsletter replies"
        description="Upload who replied to a newsletter. Each reply shows on its account and becomes a task on My day."
      />
      <div className="flex flex-col gap-5 px-4 py-5 md:px-6">
        <Card>
          <CardHeader title={`Last ${DAYS} days`} />
          <CardBody>
            <div className="grid gap-3 sm:grid-cols-3">
              <Count label="Acted on" value={stats.data?.acted_on} hint={`of ${formatNumber(stats.data?.signals ?? 0)} replies`} />
              <Count label="Acted on within 2 days" value={stats.data?.acted_within_2_days} hint="Counted from when we got the reply" />
              <Count label="Led to a meeting" value={stats.data?.led_to_meeting} hint="An outside meeting within 30 days after the reply" />
            </div>
          </CardBody>
        </Card>

        <ReplyOwnerRow />

        <Card>
          <CardHeader title="Upload replies" />
          <CardBody className="flex flex-col gap-3">
            <p className="text-sm text-fg-muted">A CSV with the columns email, reply and date (YYYY-MM-DD). Name and newsletter are optional. Check it first: nothing is kept until you add it.</p>
            <div className="flex flex-wrap items-center gap-2">
              <input
                ref={input}
                type="file"
                accept=".csv,text/csv"
                aria-label="Replies file"
                onChange={(event) => {
                  setFile(event.target.files?.[0] ?? null);
                  setResult(null);
                }}
                className="max-w-full text-sm file:mr-3 file:rounded-md file:border file:border-border file:bg-surface file:px-3 file:py-1.5 file:text-sm"
              />
              <Button size="sm" variant="secondary" disabled={!file || upload.isPending} onClick={() => void send(true)}>
                <FileUp /> Check the file
              </Button>
              <Button size="sm" disabled={!file || upload.isPending || !result?.dry_run || result.disabled || !result.stored} onClick={() => void send(false)}>
                Add {result?.dry_run && result.stored ? formatNumber(result.stored) : ""} replies
              </Button>
            </div>
            {result ? <Summary result={result} /> : null}
          </CardBody>
        </Card>

        <RecotapUploadCard />

        <Card>
          <CardHeader title="Replies" />
          {signals.error ? (
            <ErrorState title="Couldn't load the replies" action={<Button onClick={() => void signals.refetch()}>Try again</Button>} />
          ) : signals.isLoading ? (
            <Skeleton className="h-24" />
          ) : replies.length === 0 ? (
            <EmptyState title="No replies yet" description="Upload a CSV above and they show here." />
          ) : (
            <ul className="divide-y divide-border">
              {replies.map((reply) => (
                <li key={reply.id} className="flex flex-wrap items-start gap-3 px-4 py-3 text-sm">
                  <div className="min-w-0 flex-1">
                    <p className="font-medium break-words text-fg">
                      {reply.person ? `${reply.person} · ` : ""}
                      {reply.company ?? reply.domain}
                    </p>
                    {reply.detail ? <p className="break-words text-fg-muted">{reply.detail}</p> : null}
                    <p className="text-xs text-fg-subtle">
                      {[reply.campaign, reply.date].filter(Boolean).join(" · ")}
                      {reply.domain ? (
                        <>
                          {" · "}
                          <Link to={`/accounts?q=${encodeURIComponent(reply.domain)}`} className="hover:underline">
                            Find the account
                          </Link>
                        </>
                      ) : null}
                    </p>
                  </div>
                  {reply.acted_on_at ? (
                    <Tag color="green">
                      <Check className="size-3" /> Acted on {formatRelative(reply.acted_on_at)}
                    </Tag>
                  ) : (
                    <Button size="sm" variant="secondary" disabled={acted.isPending} onClick={() => void markActed(reply.id)}>
                      Acted on
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </Page>
  );
}

export default MarketingRepliesPage;
