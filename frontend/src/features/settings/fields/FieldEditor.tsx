import { useQueryClient } from "@tanstack/react-query";
import { Lock, Plus, RotateCcw } from "lucide-react";
import { useRef } from "react";

import type { FieldRead, PicklistOption } from "@/shared/api/generated/model";
import { getListSettingFieldsQueryKey, useResetSettingField, useSaveSettingField } from "@/shared/api/generated/settings/settings";
import { isApiError } from "@/shared/api/http";
import { formatDay } from "@/shared/lib/format";
import { Button, SortableList, Tag, toast } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";
import { useDraft } from "../useDraft";
import { OptionEditor } from "./OptionEditor";

// New options carry a stand-in value until saved; the server makes the real one from the name.
const NEW = "__new_";
const isNew = (option: PicklistOption) => option.value.startsWith(NEW);

/** One field's options: rename, recolour, reorder, describe and re-flag them, add new ones where the field allows it. */
export function FieldEditor({ field, canEdit }: { field: FieldRead; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const { draft, setDraft, dirty, discard, commit } = useDraft<PicklistOption[]>(field.options);
  const save = useSaveSettingField();
  const reset = useResetSettingField();
  const counter = useRef(0);
  const options = draft ?? [];
  const where = { entity: field.entity, field: field.field };

  const update = (index: number, option: PicklistOption) => setDraft(options.map((current, i) => (i === index ? option : current)));
  const exclusive = (index: number, flag: string) =>
    setDraft((current) => (current ?? []).map((option, i) => (i === index ? option : { ...option, flags: { ...option.flags, [flag]: false } })));
  const add = () => {
    counter.current += 1;
    setDraft([...options, { value: `${NEW}${counter.current}`, label: "", color: "gray", hint: null, flags: {} }]);
  };
  const done = async (saved: FieldRead, message: string) => {
    commit(saved.options);
    await queryClient.invalidateQueries({ queryKey: getListSettingFieldsQueryKey() });
    // Every page reads its options fresh, so they change everywhere at once.
    await queryClient.invalidateQueries({ predicate: (query) => String(query.queryKey[0]).includes("/options") });
    toast.success(message);
  };
  const onSave = async () => {
    try {
      const saved = await save.mutateAsync({ ...where, data: { options: options.map((option) => (isNew(option) ? { ...option, value: "" } : option)) } });
      await done(saved, `${field.title} saved: every page offers the new options now`);
    } catch (error) {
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
        canEdit && field.customized ? (
          <Button size="sm" variant="ghost" onClick={() => void onReset()} disabled={reset.isPending}>
            <RotateCcw /> Reset to built-in
          </Button>
        ) : undefined
      }
      save={{ dirty, saving: save.isPending, onSave: () => void onSave(), onDiscard: discard, disabled: options.some((option) => !option.label.trim()) }}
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
          onReorder={setDraft}
          render={(option, index) => (
            <OptionEditor
              option={option}
              groups={field.groups}
              template={field.template}
              isNew={isNew(option)}
              canRemove={canEdit && !field.fixed && options.length > 1}
              disabled={!canEdit}
              onChange={(next) => update(index, next)}
              onRemove={() => setDraft(options.filter((_, i) => i !== index))}
              onExclusive={(flag) => exclusive(index, flag)}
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
