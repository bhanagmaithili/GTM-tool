import { useQueryClient } from "@tanstack/react-query";
import { SearchCheck } from "lucide-react";
import { useState } from "react";

import {
  getListMarketingGapsQueryKey,
  useListMarketingGaps,
  useMakeMarketingGapBrief,
  useUploadSearchConsoleRows,
} from "@/shared/api/generated/marketing-gaps/marketing-gaps";
import { getListMarketingBriefsQueryKey } from "@/shared/api/generated/marketing-briefs/marketing-briefs";
import { getGetMarketingCalendarQueryKey } from "@/shared/api/generated/marketing-briefs/marketing-briefs";
import type { MarketingSearchUpload } from "@/shared/api/generated/model";
import {
  Button,
  Card,
  CardHeader,
  EmptyState,
  Field,
  Input,
  Select,
  Skeleton,
  toast,
} from "@/shared/ui";

const REASON = {
  position_8_30: "Position 8 to 30",
  low_ctr_top_10: "Top 10, CTR under 1%",
} as const;

/** Motion A gap list: Search Console queries and pages that are not branded and sit just off page one, or sit on page one and are rarely clicked. Make brief turns a row into a brief for Vinay. Nothing is sent. */
export function GapListPanel() {
  const [kind, setKind] = useState("");
  const [channel, setChannel] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [asOf, setAsOf] = useState("");
  const [checked, setChecked] = useState<MarketingSearchUpload | null>(null);
  const params = {
    ...(kind ? { kind: kind as "query" | "page" } : {}),
    ...(channel ? { channel: channel as "SEO" | "AEO" } : {}),
  };
  const query = useListMarketingGaps(params, { query: { retry: false } });
  const upload = useUploadSearchConsoleRows();
  const make = useMakeMarketingGapBrief();
  const queryClient = useQueryClient();

  if (query.isError) return null; // other roles are refused (403); the calendar says so already
  const data = query.data;
  const items = data?.items ?? [];

  const send = async (preview: boolean) => {
    if (!file) return;
    try {
      const result = await upload.mutateAsync({
        data: { file: file as unknown as string, preview, as_of: asOf || null },
      });
      if (preview) return void setChecked(result);
      setChecked(null);
      setFile(null);
      toast.success(
        `Stored ${result.rows_stored} rows, ${result.gaps} are gaps.`,
      );
      await queryClient.invalidateQueries({
        queryKey: getListMarketingGapsQueryKey(),
      });
    } catch {
      toast.error(
        "Couldn't read that file. It needs a Query or Page column with Impressions and Position.",
      );
    }
  };
  const brief = async (rowKind: "query" | "page", text: string) => {
    try {
      await make.mutateAsync({ data: { kind: rowKind, text } });
      toast.success(
        "Brief made for Vinay. It is on the calendar once it has a date.",
      );
      await queryClient.invalidateQueries({
        queryKey: getListMarketingGapsQueryKey(),
      });
      await queryClient.invalidateQueries({
        queryKey: getListMarketingBriefsQueryKey(),
      });
      await queryClient.invalidateQueries({
        queryKey: getGetMarketingCalendarQueryKey(),
      });
    } catch {
      toast.error("This row already has a brief, or is no longer a gap.");
    }
  };

  return (
    <Card className="min-w-0">
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <SearchCheck aria-hidden className="size-4 text-fg-muted" /> Motion
            A gap list
          </span>
        }
      />
      <p className="border-b border-line-subtle px-4 py-2 text-xs text-fg-muted">
        Search Console, last 28 days, not branded: at least 50 impressions at
        position 8 to 30, or under 1% CTR in the top 10. Owner Vinay.
      </p>
      <form
        aria-label="Upload Search Console file"
        className="flex flex-wrap items-end gap-3 border-b border-line-subtle px-4 py-3"
        onSubmit={(event) => {
          event.preventDefault();
          void send(true);
        }}
      >
        <Field label="Queries or Pages CSV">
          <Input
            type="file"
            accept=".csv,text/csv"
            onChange={(event) => {
              setFile(event.target.files?.[0] ?? null);
              setChecked(null);
            }}
          />
        </Field>
        <Field label="Covers up to (today if empty)">
          <Input
            type="date"
            value={asOf}
            onChange={(event) => setAsOf(event.target.value)}
          />
        </Field>
        <Button
          type="submit"
          size="sm"
          variant="secondary"
          disabled={!file || upload.isPending}
        >
          Check file
        </Button>
        {checked ? (
          <Button
            type="button"
            size="sm"
            variant="primary"
            disabled={upload.isPending}
            onClick={() => void send(false)}
          >
            Store {checked.rows_stored} rows
          </Button>
        ) : null}
      </form>
      {checked ? (
        <p
          className="border-b border-line-subtle px-4 py-2 text-sm text-fg-muted"
          role="status"
        >
          {checked.kind === "query" ? "Queries" : "Pages"}: {checked.rows_total}{" "}
          rows read, {checked.gaps} are gaps
          {checked.bad.length
            ? `, ${checked.bad.length} could not be read (first: line ${String(checked.bad[0].line)})`
            : ""}
          . Nothing is stored until you press Store.
        </p>
      ) : null}
      <div className="flex flex-wrap items-center gap-2 border-b border-line-subtle px-4 py-2">
        <div className="w-48">
          <Select
            aria-label="Show"
            value={kind}
            onChange={(event) => setKind(event.target.value)}
          >
            <option value="">Queries and pages</option>
            <option value="query">Queries</option>
            <option value="page">Pages</option>
          </Select>
        </div>
        <div className="w-40">
          <Select
            aria-label="Channel"
            value={channel}
            onChange={(event) => setChannel(event.target.value)}
          >
            <option value="">SEO and AEO</option>
            <option value="SEO">SEO</option>
            <option value="AEO">AEO</option>
          </Select>
        </div>
        {data?.as_of ? (
          <span className="ml-auto text-xs text-fg-muted">
            Numbers to {data.as_of}
            {data.stale_days != null && data.stale_days > 35
              ? ` (${data.stale_days} days old: upload a new export)`
              : ""}
          </span>
        ) : null}
      </div>
      {query.isLoading ? (
        <Skeleton className="m-4 h-16" />
      ) : !items.length ? (
        <EmptyState
          title={
            data?.has_queries || data?.has_pages
              ? "No gaps under the rule"
              : "No Search Console file yet"
          }
          description={
            data?.has_queries || data?.has_pages
              ? "Change the filters, or upload a newer export."
              : "Upload the Queries or Pages CSV from Search Console (sc-domain:beacon.li, last 28 days)."
          }
        />
      ) : (
        <ul className="divide-y divide-line-subtle">
          {items.map((row) => (
            <li
              key={`${row.kind}-${row.text}`}
              className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 text-sm"
            >
              <span className="min-w-[12rem] flex-1 break-all font-medium text-fg">
                {row.text}
              </span>
              <span className="rounded-full border border-line-subtle px-2 py-0.5 text-xs text-fg-muted">
                {row.channel}
              </span>
              <span className="text-xs text-fg-muted">
                {row.impressions.toLocaleString("en-GB")} impressions · position{" "}
                {row.position.toFixed(1)} · CTR {(row.ctr * 100).toFixed(1)}% ·{" "}
                {REASON[row.reason]} · {row.owner}
              </span>
              {row.brief_id ? (
                <span className="text-xs text-fg-muted">Brief made</span>
              ) : (
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={make.isPending}
                  aria-label={`Make brief for ${row.text}`}
                  onClick={() => void brief(row.kind, row.text)}
                >
                  Make brief
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
