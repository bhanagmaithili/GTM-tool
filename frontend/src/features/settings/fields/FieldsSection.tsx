import { useState } from "react";
import { useSearchParams } from "react-router-dom";

import type { FieldRead } from "@/shared/api/generated/model";
import { useListSettingFields } from "@/shared/api/generated/settings/settings";
import { cn } from "@/shared/lib/cn";
import { Card, EmptyState, ErrorState, SearchInput, Skeleton, Tag } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { FieldEditor } from "./FieldEditor";

const ENTITIES: { key: string; label: string }[] = [
  { key: "prospect", label: "Prospects" },
  { key: "account", label: "Accounts" },
  { key: "deal", label: "Deals" },
  { key: "meeting", label: "Meetings" },
  { key: "call", label: "Calls" },
  { key: "touch", label: "Email and WhatsApp touches" },
  { key: "knowledge", label: "Team knowledge" },
  { key: "partner", label: "Partnerships" },
];

const keyOf = (field: FieldRead) => `${field.entity}.${field.field}`;

function matches(field: FieldRead, query: string): boolean {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const text = `${field.title} ${field.description} ${field.options.map((option) => option.label).join(" ")}`.toLowerCase();
  return words.every((word) => text.includes(word));
}

/** Every dropdown's options in one place: pick a field, change what it offers. */
export function FieldsSection({ me, canEdit }: SectionProps) {
  const mayEditWith = (capability: string | null | undefined) => !!capability && (me.capabilities ?? []).includes(capability);
  const fields = useListSettingFields({ query: { staleTime: 60_000 } });
  const [params, setParams] = useSearchParams();
  const [query, setQuery] = useState("");
  if (fields.isLoading) return <Skeleton className="h-96" />;
  if (fields.error || !fields.data) return <ErrorState title="Couldn't load the fields" />;

  const editable = fields.data.filter((field) => field.section === "fields");
  const shown = editable.filter((field) => matches(field, query));
  const selected = editable.find((field) => keyOf(field) === params.get("field")) ?? shown[0];
  const pick = (field: FieldRead) => setParams((current) => ({ ...Object.fromEntries(current), field: keyOf(field) }), { replace: true });

  return (
    <div className="grid gap-4 xl:grid-cols-[17rem_minmax(0,1fr)]">
      <Card className="h-fit min-w-0 xl:sticky xl:top-4">
        <div className="border-b border-line-subtle p-2">
          <SearchInput value={query} onChange={setQuery} placeholder="Find a field or option" aria-label="Find a field or option" />
        </div>
        <nav aria-label="Fields" className="flex max-h-64 flex-col gap-3 overflow-y-auto p-2 xl:max-h-[calc(100vh-12rem)]">
          {ENTITIES.map((entity) => {
            const items = shown.filter((field) => field.entity === entity.key);
            if (!items.length) return null;
            return (
              <div key={entity.key}>
                <p className="px-2 pb-1 text-xs font-medium text-fg-muted">{entity.label}</p>
                {items.map((field) => (
                  <button
                    key={keyOf(field)}
                    type="button"
                    onClick={() => pick(field)}
                    aria-current={selected && keyOf(selected) === keyOf(field) ? "true" : undefined}
                    className={cn(
                      "flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-sm transition-colors",
                      selected && keyOf(selected) === keyOf(field) ? "bg-surface-overlay text-fg" : "text-fg-muted hover:bg-surface-raised hover:text-fg",
                    )}
                  >
                    <span className="truncate">{field.title}</span>
                    <span className="flex shrink-0 items-center gap-1 text-xs tabular-nums">
                      {field.customized ? <Tag color="blue">Changed</Tag> : null}
                      {field.options.length}
                    </span>
                  </button>
                ))}
              </div>
            );
          })}
          {!shown.length ? <p className="px-2 py-4 text-sm text-fg-muted">No field or option matches.</p> : null}
        </nav>
      </Card>
      {selected ? (
        // A field open to everyone (the marketing channels), or to a capability's holders (Partnerships' tags), is editable by them as themselves.
        <FieldEditor key={keyOf(selected)} field={selected} canEdit={canEdit || ((selected.anyone_edits || mayEditWith(selected.edit_capability)) && !me.impersonated_by)} canReset={canEdit} />
      ) : (
        <EmptyState title="Pick a field" description="Choose a field on the left to see its options." />
      )}
    </div>
  );
}
