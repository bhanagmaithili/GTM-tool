import { useQueryClient } from "@tanstack/react-query";
import { Lock, Plus, RotateCcw } from "lucide-react";
import { useRef, useState } from "react";

import type { FieldRead, PicklistOption } from "@/shared/api/generated/model";
import { getListSettingFieldsQueryKey, useResetSettingField, useSaveSettingField } from "@/shared/api/generated/settings/settings";
import { isApiError } from "@/shared/api/http";
import { formatDay } from "@/shared/lib/format";
import { Button, SortableList, Tag, toast } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";
import { useDraft } from "../useDraft";
import { renamesFor, type Renamed } from "./itemEdits";
import { OptionEditor } from "./OptionEditor";

// New options carry a stand-in value until saved; the server makes the real one from the name.
const NEW = "__new_";
const isNew = (option: PicklistOption) => option.value.startsWith(NEW);

/** One field's options: rename, recolour, reorder, describe and re-flag them, add new ones where the field allows it.
 * canReset: putting a field back on its built-in options, which stays with admins even where anyone may edit. */
export function FieldEditor({ field, canEdit, canReset = canEdit }: { field: FieldRead; canEdit: boolean; canReset?: boolean }) {
  const queryClient = useQueryClient();
  const { draft, setDraft, dirty, discard, commit } = useDraft<PicklistOption[]>(field.options);
  // The version the unsaved edits started from: the save is refused (409) if someone changed the options since.
  const [startedFrom, setStartedFrom] = useState(field.version);
  const change: typeof setDraft = (next) => {
    if (!dirty) setStartedFrom(field.version);
    setDraft(next);
  };
  const save = useSaveSettingField();
  const reset = useResetSettingField();
  const counter = useRef(0);
  // Per option: the saved choices renamed in this edit, so the records using them follow.
  const [renamed, setRenamed] = useState<Record<string, Renamed>>({});
  const options = draft ?? [];
  const where = { entity: field.entity, field: field.field };

  const update = (index: number, option: PicklistOption) => change(options.map((current, i) => (i === index ? option : current)));
  const exclusive = (index: number, flag: string) =>
    change((current) => (current ?? []).map((option, i) => (i === index ? option : { ...option, flags: { ...option.flags, [flag]: false } })));
  const add = () => {
    counter.current += 1;
    change([...options, { value: `${NEW}${counter.current}`, label: "", color: "gray", hint: null, flags: {}, items: field.items ? [] : null }]);
  };
  const discardAll = () => {
    discard();
    setRenamed({});
  };
  const done = async (saved: FieldRead, message: string) => {
    // The saved field, version included, is the new starting point straight away, before the list refetches.
    queryClient.setQueryData<FieldRead[]>(getListSettingFieldsQueryKey(), (list) => list?.map((item) => (item.entity === saved.entity && item.field === saved.field ? saved : item)));
    commit(saved.options);
    setRenamed({});
    await queryClient.invalidateQueries({ queryKey: getListSettingFieldsQueryKey() });
    // Every page reads its options fresh, so they change everywhere at once (the lead inbox reads the marketing channels).
    await queryClient.invalidateQueries({ predicate: (query) => String(query.queryKey[0]).includes("/options") || String(query.queryKey[0]).endsWith("/intake/sources") });
    toast.success(message);
  };
  const onSave = async () => {
    try {
      const data = { options: options.map((option) => (isNew(option) ? { ...option, value: "" } : option)), renames: renamesFor(options, renamed), version: dirty ? startedFrom : field.version };
      const saved = await save.mutateAsync({ ...where, data });
      await done(saved, `${field.title} saved: every page offers the new options now`);
    } catch (error) {
      if (isApiError(error) && error.status === 409) {
        // Someone saved meanwhile: fetch their list, so discarding shows it.
        void queryClient.invalidateQueries({ queryKey: getListSettingFieldsQueryKey() });
        toast.error(error.message, { action: { label: "Discard mine", onClick: discardAll } });
        return;
      }
      toast.error(isApiError(error) ? error.message : "Couldn't save the options");
    }
  };
  const onReset = async () => {
    if (!window.confirm(`Put ${field.title.toLowerCase()} back to the built-in options? Your changes to this field are lost.`)) return;
    try {
      await done(await reset.mutateAsync(where), `${field.title} are back to the built-in options`);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't reset the options");
    }
  };

  return (
    <SettingsCard
      title={field.title}
      description={field.description}
      status={field.customized ? <Tag color="blue">Changed</Tag> : <Tag>Built-in</Tag>}
      actions={
        canReset && field.customized ? (
          <Button size="sm" variant="ghost" onClick={() => void onReset()} disabled={reset.isPending}>
            <RotateCcw /> Reset to built-in
          </Button>
        ) : undefined
      }
      save={{ dirty, saving: save.isPending, onSave: () => void onSave(), onDiscard: discardAll, disabled: options.some((option) => !option.label.trim()) }}
      readOnlyNote={canEdit ? undefined : "Only admins can change these options."}
    >
      <div className="flex flex-col gap-2 px-4 py-3">
        {field.customized && field.updated_by ? (
          <p className="text-xs text-fg-muted">{`Last changed by ${field.updated_by.name}${field.updated_at ? ` on ${formatDay(field.updated_at.slice(0, 10))}` : ""}.`}</p>
        ) : null}
        {field.fixed ? (
          <p className="flex items-start gap-1.5 text-xs text-fg-muted">
            <Lock aria-hidden className="mt-0.5 size-3.5 shrink-0" />
            The CRM&apos;s rules still check these exact values, so you can rename, recolour, reorder, describe and re-flag them, but not add or remove any yet.
          </p>
        ) : null}
        <div className="flex flex-wrap items-center gap-1.5" aria-label="Preview">
          <span className="text-xs text-fg-muted">Preview</span>
          {options.map((option) => (
            <Tag key={option.value} color={option.color ?? "gray"}>
              {option.label || "Untitled"}
            </Tag>
          ))}
        </div>
        <SortableList
          items={options}
          id={(option) => option.value}
          disabled={!canEdit}
          onReorder={change}
          render={(option, index) => (
            <OptionEditor
              option={option}
              groups={field.groups}
              template={field.template}
              isNew={isNew(option)}
              canRemove={canEdit && !field.fixed && options.length > 1 && !field.locked.includes(option.value)}
              disabled={!canEdit}
              onChange={(next) => update(index, next)}
              onRemove={() => change(options.filter((_, i) => i !== index))}
              onExclusive={(flag) => exclusive(index, flag)}
              itemsTitle={field.items}
              savedItems={field.options.find((current) => current.value === option.value)?.items ?? []}
              renamed={renamed[option.value]}
              onItems={(items, next) => {
                update(index, { ...option, items });
                setRenamed((current) => ({ ...current, [option.value]: next }));
              }}
            />
          )}
        />
        {canEdit && !field.fixed ? (
          <Button size="sm" variant="ghost" className="self-start" onClick={add}>
            <Plus /> Add option
          </Button>
        ) : null}
      </div>
    </SettingsCard>
  );
}
