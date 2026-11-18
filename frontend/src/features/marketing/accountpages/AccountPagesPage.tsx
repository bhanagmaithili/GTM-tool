import { ExternalLink } from "lucide-react";
import { Link } from "react-router-dom";

import { useListAccountPages } from "@/shared/api/generated/content/content";
import type { AccountPageRow } from "@/shared/api/generated/model";
import { EmptyState, ErrorState, Page, PageHeader, Skeleton, Tag } from "@/shared/ui";

const STATUS: Record<string, string> = { draft: "Draft", in_review: "In review", sent_back: "Sent back", approved: "Approved", posted: "Posted", archived: "Archived" };
const FRAMER: Record<string, string> = { staged: "A draft in Framer", live: "Live on the website", failed: "Not in Framer", none: "Waiting" };

const framerLine = (row: AccountPageRow) => (row.framer_state ? FRAMER[row.framer_state] ?? row.framer_state : "Not sent to Framer");

/** One line per account page: the account, where the page stands in review, and what Framer holds. Read only: a page is written and approved in Review & send, and made live in Framer by a person. */
export default function AccountPagesPage() {
  const pages = useListAccountPages(undefined, { query: { staleTime: 10_000 } });
  const rows = pages.data ?? [];
  return (
    <Page>
      <PageHeader title="Account pages" description="A page about one account. An approved page becomes a draft in Framer; a person makes it live there. Nothing is published from here." />
      {pages.isLoading ? <Skeleton className="h-24" /> : null}
      {pages.isError ? <ErrorState title="Couldn't load the account pages" /> : null}
      {!pages.isLoading && !pages.isError && rows.length === 0 ? <EmptyState title="No account pages yet" description="Make one in Review & send: New piece, kind Account page, linked to the customer." /> : null}
      <ul className="flex flex-col gap-2" data-tour="account-pages-list">
        {rows.map((row) => (
          <li key={row.piece_id} className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border p-3">
            <div className="flex flex-col">
              <span className="font-medium">{row.account_name ?? "No account linked"}</span>
              <span className="text-sm text-fg-muted">{row.title}{row.has_text ? "" : " · no text yet"}</span>
              {row.note ? <span className="text-sm text-fg-muted">{row.note}</span> : null}
            </div>
            <div className="flex items-center gap-2">
              <Tag color="gray">{STATUS[row.status] ?? row.status}</Tag>
              <Tag color={row.framer_state === "live" ? "green" : "blue"}>{framerLine(row)}</Tag>
              {row.framer_link ? (
                <a className="inline-flex items-center gap-1 text-sm text-accent underline" href={row.framer_link} target="_blank" rel="noreferrer">
                  Open the draft <ExternalLink className="h-3 w-3" aria-hidden />
                </a>
              ) : null}
              <Link className="text-sm text-accent underline" to="/marketing/review-send">Open in Review & send</Link>
            </div>
          </li>
        ))}
      </ul>
    </Page>
  );
}
