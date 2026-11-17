import { Ban } from "lucide-react";
import { useState } from "react";

import { isApiError } from "@/shared/api/http";
import {
  Button,
  ErrorState,
  Input,
  Select,
  Skeleton,
  Tag,
  Textarea,
  toast,
} from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";
import {
  CODES,
  domainsOf,
  useAddExcluded,
  useExcluded,
  useRemoveExcluded,
  type ExcludedView,
} from "./excludedApi";

const when = (iso: string) =>
  new Date(iso).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });

function Row({
  row,
  canEdit,
  onRemove,
  busy,
}: {
  row: ExcludedView;
  canEdit: boolean;
  onRemove?: () => void;
  busy?: boolean;
}) {
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-sm">
      <span className="min-w-0 flex-1 basis-56">
        <span className="font-medium text-fg">{row.name}</span>{" "}
        <span className="text-fg-muted">{row.domain}</span>
        <span className="block text-xs text-fg-muted">
          {row.reason ? `${row.reason}. ` : ""}
          {row.removed_at
            ? `Removed ${when(row.removed_at)}${row.removed_by ? ` by ${row.removed_by}` : ""}. `
            : ""}
          Added {when(row.added_at)}
          {row.added_by ? ` by ${row.added_by}` : ""}.{" "}
          {row.in_crm
            ? `In the CRM, ${row.people_open} ${row.people_open === 1 ? "person" : "people"} not rejected yet.`
            : "Not in the CRM."}
        </span>
      </span>
      <Tag>{row.code_label}</Tag>
      {onRemove && canEdit ? (
        <Button size="sm" variant="ghost" disabled={busy} onClick={onRemove}>
          Remove
        </Button>
      ) : null}
    </li>
  );
}

/**
 * Companies Sales must not source, research, prospect or email: a competitor, or a company we only work with as a partner. Deals and history stay,
 * Partnerships is not affected, and campaign steps already due wait in Needs you for the rep to end. People are rejected by the Data tool, not here.
 */
export function ExcludedCompaniesCard({ canEdit }: { canEdit: boolean }) {
  const list = useExcluded();
  const add = useAddExcluded();
  const remove = useRemoveExcluded();
  const [text, setText] = useState("");
  const [code, setCode] = useState("competitor");
  const [reason, setReason] = useState("");
  const [showHistory, setShowHistory] = useState(false);

  if (list.isError)
    return <ErrorState title="Couldn't load the excluded companies" />;
  if (!list.data) return <Skeleton className="h-40" />;
  const domains = domainsOf(text);

  const onAdd = async () => {
    try {
      const result = await add.mutateAsync(
        domains.map((domain) => ({
          domain,
          code,
          reason: reason.trim() || null,
        })),
      );
      setText("");
      setReason("");
      if (result.skipped.length)
        toast.error("Some were left out", {
          description: result.skipped.join(" "),
        });
      else
        toast.success(`${result.added.length} excluded`, {
          description: "Sales stops sourcing, prospecting and emailing them.",
        });
    } catch (error) {
      toast.error("Couldn't add them", {
        description: isApiError(error) ? error.message : undefined,
      });
    }
  };
  const onRemove = async (row: ExcludedView) => {
    try {
      const result = await remove.mutateAsync(row.id);
      toast.success(`${row.name} is no longer excluded`, {
        description: result.people_restored
          ? `${result.people_restored} rejected people came back.`
          : undefined,
      });
    } catch (error) {
      toast.error("Couldn't remove it", {
        description: isApiError(error) ? error.message : undefined,
      });
    }
  };

  return (
    <SettingsCard
      title="Excluded companies"
      icon={<Ban className="size-4" />}
      description="Companies Sales must not source, research, prospect or email: a competitor, or a company we work with only as a partner. Deals and history stay, Partnerships is not affected, and campaign steps already due wait in Needs you for the rep to end."
      readOnlyNote={canEdit ? undefined : "Only admins change this list."}
    >
      <div className="flex flex-col gap-4 p-4">
        {list.data.live.length === 0 ? (
          <p className="text-sm text-fg-muted">No company is excluded.</p>
        ) : (
          <ul className="divide-y divide-line-subtle">
            {list.data.live.map((row) => (
              <Row
                key={row.id}
                row={row}
                canEdit={canEdit}
                busy={remove.isPending}
                onRemove={() => void onRemove(row)}
              />
            ))}
          </ul>
        )}
        {canEdit ? (
          <div className="flex flex-col gap-2">
            <Textarea
              aria-label="Company domains"
              rows={2}
              placeholder="Domains, one per line: rocketlane.com"
              value={text}
              onChange={(event) => setText(event.target.value)}
            />
            <div className="flex flex-wrap items-center gap-2">
              <Select
                aria-label="Why"
                value={code}
                onChange={(event) => setCode(event.target.value)}
              >
                {CODES.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
              <Input
                aria-label="Note"
                className="min-w-48 flex-1"
                placeholder="Note (optional)"
                value={reason}
                onChange={(event) => setReason(event.target.value)}
              />
              <Button
                size="sm"
                disabled={domains.length === 0 || add.isPending}
                onClick={() => void onAdd()}
              >
                {domains.length > 1
                  ? `Exclude ${domains.length} companies`
                  : "Exclude"}
              </Button>
            </div>
          </div>
        ) : null}
        {list.data.history.length ? (
          <div>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => setShowHistory((on) => !on)}
            >
              {showHistory
                ? "Hide history"
                : `History (${list.data.history.length} removed)`}
            </Button>
            {showHistory ? (
              <ul className="divide-y divide-line-subtle">
                {list.data.history.map((row) => (
                  <Row key={row.id} row={row} canEdit={false} />
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}
      </div>
    </SettingsCard>
  );
}
