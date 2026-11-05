import { PencilLine } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { useListContactEdits } from "@/shared/api/generated/prospects/prospects";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { EmptyState, ErrorState, Select, Skeleton } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { SettingsCard } from "../ui/SettingsCard";

const show = (value: unknown) =>
  value === null || value === undefined || value === ""
    ? "empty"
    : Array.isArray(value)
      ? value
          .map((item) =>
            typeof item === "object" && item && "number" in item
              ? String(item.number)
              : String(item),
          )
          .join(", ") || "empty"
      : String(value);

/** Every change reps made to a prospect's phone, email or LinkedIn, newest first, to look over in bulk (Rakesh, 5 Nov). */
export function ContactEditsSection(_props: SectionProps) {
  const [days, setDays] = useState(30);
  const query = useListContactEdits({ days });
  return (
    <SettingsCard
      title="Contact edits"
      icon={<PencilLine aria-hidden className="size-4 text-fg-muted" />}
      description="Phone, email and LinkedIn changes on prospects, by anyone. Each prospect's History shows its own."
      actions={
        <Select
          aria-label="How far back"
          value={String(days)}
          onChange={(event) => setDays(Number(event.target.value))}
          className="h-8 w-40"
        >
          {[7, 30, 90].map((value) => (
            <option key={value} value={value}>
              Last {value} days
            </option>
          ))}
        </Select>
      }
    >
      {query.isLoading ? (
        <Skeleton className="m-4 h-40" />
      ) : query.error || !query.data ? (
        <ErrorState title="Couldn't load the contact edits" />
      ) : query.data.length ? (
        <ul className="divide-y divide-line-subtle">
          {query.data.map((edit, index) => (
            <li
              key={`${edit.prospect_id}-${edit.field}-${edit.occurred_at}-${index}`}
              className="flex gap-3 px-4 py-2.5 text-sm"
            >
              <time
                dateTime={edit.occurred_at}
                title={formatDateTime(edit.occurred_at)}
                className="w-24 shrink-0 pt-0.5 text-xs text-fg-subtle"
              >
                {formatRelative(edit.occurred_at)}
              </time>
              <div className="min-w-0 flex-1">
                <p className="break-words text-fg">
                  <Link
                    to={`/prospects/${edit.prospect_id}`}
                    className="font-medium hover:underline"
                  >
                    {edit.prospect}
                  </Link>
                  {edit.account ? (
                    <span className="text-fg-muted"> · {edit.account}</span>
                  ) : null}
                  : {edit.field_label}{" "}
                  <span className="text-fg-muted">{show(edit.before)}</span> →{" "}
                  {show(edit.after)}
                </p>
                <p className="text-xs text-fg-muted">
                  {edit.actor?.name ?? "Someone"}
                </p>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState
          title="No contact edits"
          description="When someone changes a prospect's phone, email or LinkedIn, it shows up here."
        />
      )}
    </SettingsCard>
  );
}
