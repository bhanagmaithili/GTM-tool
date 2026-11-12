import { useMemo } from "react";

import { useGetAlertRules } from "@/shared/api/generated/alerts/alerts";
import { useGetPromptLibrary, useGetPrompts } from "@/shared/api/generated/prompts/prompts";
import { getGetPipelineSettingsQueryKey, useGetPipelineSettings, useListSettingFields } from "@/shared/api/generated/settings/settings";
import { WORKSPACE_HEADER } from "@/shared/session/workspace";
import { slug } from "./anchors";
import { ENTITIES } from "./fields/entities";
import type { SectionInfo } from "./sections";
import type { SettingsIndexEntry } from "./settingsIndex.generated";
import { STATIC_SETTINGS } from "./staticSettings";

const STALE = 60_000;

/**
 * The settings that live in data, not in the page's code: every field and option on Fields & options, each alert rule and
 * its settings, the pipeline's stages, and the prompts. They are asked for only while a settings search is open, only for
 * sections the person may open, from the same calls those pages make (so the answer is usually already cached).
 */
export function useDataSettings(visible: SectionInfo[], enabled: boolean): SettingsIndexEntry[] {
  const can = (key: string) => enabled && visible.some((section) => section.key === key);
  const fields = useListSettingFields({ query: { enabled: can("fields"), staleTime: STALE } });
  const alerts = useGetAlertRules({ query: { enabled: can("alerts"), staleTime: STALE } });
  const stages = useGetPipelineSettings({ query: { enabled: can("pipeline"), staleTime: STALE, queryKey: [...getGetPipelineSettingsQueryKey(), "sales"] }, request: { headers: { [WORKSPACE_HEADER]: "sales" } } });
  const prompts = useGetPrompts({ query: { enabled: can("prompts"), staleTime: STALE } });
  const library = useGetPromptLibrary({ query: { enabled: can("prompts"), staleTime: STALE } });

  return useMemo(() => {
    const entries: SettingsIndexEntry[] = [...STATIC_SETTINGS];
    for (const field of (fields.data ?? []).filter((item) => item.section === "fields")) {
      // The Fields page picks its field in the address; ?find (and ?in, the field's card) is what scrolls to and rings the row.
      const open = `/settings/fields?field=${encodeURIComponent(`${field.entity}.${field.field}`)}`;
      entries.push({ section: "fields", kind: "row", title: field.title, card: ENTITIES.find((entity) => entity.key === field.entity)?.label, help: field.description, anchor: slug(field.title), url: `${open}&find=${encodeURIComponent(slug(field.title))}` });
      for (const option of field.options) {
        if (option.label) entries.push({ section: "fields", kind: "row", title: option.label, card: field.title, anchor: slug(option.label), cardAnchor: slug(field.title), url: `${open}&find=${encodeURIComponent(slug(option.label))}&in=${encodeURIComponent(slug(field.title))}` });
      }
    }
    for (const rule of alerts.data?.rules ?? []) {
      entries.push({ section: "alerts", kind: "card", title: rule.label, anchor: slug(rule.label), help: rule.description });
      for (const field of rule.fields) entries.push({ section: "alerts", kind: "row", title: field.label, card: rule.label, cardAnchor: slug(rule.label), anchor: slug(field.label), help: field.hint ?? undefined });
    }
    for (const stage of stages.data?.stages ?? []) entries.push({ section: "pipeline", kind: "row", title: stage.label, card: "Deal stages", anchor: slug(stage.label), cardAnchor: "deal-stages", help: "A deal stage" });
    for (const prompt of prompts.data?.prompts ?? []) entries.push({ section: "prompts", kind: "card", title: prompt.label, anchor: slug(prompt.label), help: prompt.description });
    for (const entry of library.data?.prompts ?? []) entries.push({ section: "prompts", kind: "row", title: entry.title, card: entry.step, help: entry.purpose, anchor: slug(entry.title) });
    return entries.filter((entry) => visible.some((section) => section.key === entry.section));
  }, [fields.data, alerts.data, stages.data, prompts.data, library.data, visible]);
}
