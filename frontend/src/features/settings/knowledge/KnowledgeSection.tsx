import { useQueryClient } from "@tanstack/react-query";
import { BookOpen, FileText, Globe, Plus, Type } from "lucide-react";
import { useState } from "react";

import { getListKnowledgeSourcesQueryKey, useListKnowledgeSources } from "@/shared/api/generated/knowledge/knowledge";
import type { KnowledgeLibrary, KnowledgeSource } from "@/shared/api/generated/model";
import { formatNumber, formatRelative } from "@/shared/lib/format";
import { Button, EmptyState, ErrorState, Skeleton, Tag, Tooltip } from "@/shared/ui";
import type { SectionProps } from "@/features/settings/sectionProps";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";
import { AddSourceDialog } from "./AddSourceDialog";
import { SourceSheet } from "./SourceSheet";
import { TrySearchCard } from "./TrySearchCard";
import { audienceLabel, briefState } from "./knowledge";

const ORIGIN = { google: Globe, pdf: FileText, text: Type } as const;
const ROLES = [
  { key: "sdr", label: "SDRs" },
  { key: "ae", label: "AEs" },
  { key: "leadership", label: "Leadership" },
] as const;

function SourceRow({ source, kinds, onOpen }: { source: KnowledgeSource; kinds: KnowledgeLibrary["kinds"]; onOpen: () => void }) {
  const Icon = ORIGIN[source.origin];
  const state = briefState(source);
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5">
      <Icon aria-hidden className="size-4 shrink-0 text-fg-muted" />
      <button type="button" onClick={onOpen} className="min-w-0 flex-1 basis-56 text-left">
        <span className="block truncate text-sm font-medium text-fg hover:underline">{source.title}</span>
        <span className="block truncate text-xs text-fg-muted">
          {kinds.find((kind) => kind.value === source.kind)?.label ?? source.kind} · {audienceLabel(source.audience)} · {formatNumber(source.words)} words
          {source.synced_at ? ` · checked ${formatRelative(source.synced_at)}` : ""}
        </span>
      </button>
      {source.status === "pending" ? (
        <Tag color="blue">Fetching</Tag>
      ) : source.status === "error" ? (
        <Tooltip content={source.error ?? "The CRM couldn't read it"}>
          <span>
            <Tag color="red">Can't be read</Tag>
          </span>
        </Tooltip>
      ) : null}
      <Tooltip content={state.hint}>
        <span>
          <Tag color={state.color}>{state.label}</Tag>
        </span>
      </Tooltip>
    </li>
  );
}

/** How much of Zippy's standing brief each role gets, against the budget. */
function BriefMeter({ library }: { library: KnowledgeLibrary }) {
  const over = ROLES.filter((role) => (library.brief_used[role.key] ?? 0) > library.brief_budget);
  return (
    <p className="border-t border-line-subtle px-4 py-2.5 text-xs text-fg-muted">
      Always in mind, per role:{" "}
      {ROLES.map((role) => `${role.label} ${formatNumber(library.brief_used[role.key] ?? 0)}`).join(" · ")} of {formatNumber(library.brief_budget)} characters.
      {over.length ? ` Over for ${over.map((role) => role.label).join(" and ")}: the rest of those notes are only searched, so summarise or trim them.` : ""}
    </p>
  );
}

/** The documents Zippy works from: the sales SOP, training, the comp plan, battlecards, scripts. */
export function KnowledgeSection({ canEdit }: SectionProps) {
  const queryClient = useQueryClient();
  const library = useListKnowledgeSources();
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: getListKnowledgeSourcesQueryKey() });

  if (library.isLoading) return <Skeleton className="h-64" />;
  if (library.error || !library.data) return <ErrorState title="Team knowledge didn't load" action={<Button onClick={() => void library.refetch()}>Retry</Button>} />;
  const data = library.data;
  const editable = canEdit && data.can_edit;

  return (
    <div className="flex flex-col gap-4">
      <SettingsCard
        title="Team knowledge"
        icon={<BookOpen aria-hidden className="size-4 text-fg-muted" />}
        description="The team's own documents Zippy works from when it preps a call, debriefs one or answers how Beacon sells. Each role's Zippy reads what's meant for it."
        actions={
          editable ? (
            <Button size="sm" variant="primary" onClick={() => setAdding(true)}>
              <Plus /> Add a source
            </Button>
          ) : undefined
        }
        readOnlyNote={editable ? undefined : "Admins and whoever manages the team add and change sources."}
      >
        {data.items.length ? (
          <ul className="divide-y divide-line-subtle">
            {data.items.map((source) => (
              <SourceRow key={source.id} source={source} kinds={data.kinds} onOpen={() => setOpen(source.id)} />
            ))}
          </ul>
        ) : (
          <EmptyState
            className="py-8"
            title="No sources yet"
            description="Add the Sales SOP, the BDR training manual, the comp plan and the battlecards, and Zippy works from them."
            action={editable ? <Button onClick={() => setAdding(true)}>Add a source</Button> : undefined}
          />
        )}
        <BriefMeter library={data} />
      </SettingsCard>
      <TrySearchCard />
      {adding ? <AddSourceDialog kinds={data.kinds} onClose={() => setAdding(false)} onAdded={refresh} /> : null}
      {open ? (
        <SourceSheet sourceId={open} kinds={data.kinds} canEdit={editable} directLimit={data.direct_brief_limit} onClose={() => setOpen(null)} onChanged={refresh} />
      ) : null}
    </div>
  );
}
