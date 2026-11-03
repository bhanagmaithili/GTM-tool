import { useQueryClient } from "@tanstack/react-query";
import { Layers, Plus } from "lucide-react";
import { useRef, useState } from "react";

import type { PipelineRead, StageWrite } from "@/shared/api/generated/model";
import { getGetPipelineSettingsQueryKey, useGetPipelineSettings, useSavePipelineSettings } from "@/shared/api/generated/settings/settings";
import { isApiError } from "@/shared/api/http";
import { useMe } from "@/shared/session/me";
import { WORKSPACE_HEADER, workingIn, type Workspace } from "@/shared/session/workspace";
import { Button, ErrorState, Segmented, Skeleton, SortableList, Tag, toast } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { SettingsCard } from "../ui/SettingsCard";
import { useDraft } from "../useDraft";
import { EngagementCard } from "./EngagementCard";
import { SopCheck } from "./SopCheck";
import { missingSopStages, withSopStages } from "./sopStages";
import { StageRow, type StageDraft } from "./StageRow";

const drafts = (data: PipelineRead | undefined): StageDraft[] | undefined => data?.stages.map((stage) => ({ ...stage, key: stage.id }));

const USES = [
  { title: "Open or closed", text: "Open stages are the live pipeline and the forecast; a closed stage ends the deal." },
  { title: "Funnel step", text: "Groups the pipeline summary on the Deals page into TOFU, MOFU and BOFU." },
  { title: "Stage limit", text: "A deal sitting longer shows as Over stage limit, and is flagged in the Monday brief and the risk list." },
  { title: "Win odds", text: "Weights each deal's value in the forecast." },
];

/**
 * The deal stages and everything keyed by them, edited together and saved in one go. The partnerships team edits the
 * partner pipeline here too (spec 46.5), with Sales | Partnerships; it opens on the workspace they're in.
 */
export function PipelineSection({ canEdit }: SectionProps) {
  const { data: me } = useMe();
  const [workspace, setWorkspace] = useState<Workspace>(() => workingIn() ?? (me?.home_workspace === "partner" ? "partner" : "sales"));
  if (!me?.workspaces?.includes("partner")) return <PipelineStages canEdit={canEdit} workspace="sales" />;
  return (
    <div className="flex flex-col gap-4">
      <Segmented label="Pipeline" options={WORKSPACES} value={workspace} onChange={setWorkspace} className="self-start" />
      <PipelineStages key={workspace} canEdit={canEdit} workspace={workspace} />
    </div>
  );
}

const WORKSPACES: { value: Workspace; label: string }[] = [
  { value: "sales", label: "Sales pipeline" },
  { value: "partner", label: "Partner pipeline" },
];

function PipelineStages({ canEdit, workspace }: { canEdit: boolean; workspace: Workspace }) {
  const queryClient = useQueryClient();
  const request = { headers: { [WORKSPACE_HEADER]: workspace } };
  const queryKey = [...getGetPipelineSettingsQueryKey(), workspace];
  const pipeline = useGetPipelineSettings({ query: { staleTime: 30_000, queryKey }, request });
  const save = useSavePipelineSettings({ request });
  const sales = workspace === "sales";
  const { draft, setDraft, dirty, discard, commit } = useDraft<StageDraft[]>(drafts(pipeline.data));
  const counter = useRef(0);
  if (pipeline.isLoading || !draft) return pipeline.error ? <ErrorState title="Couldn't load the pipeline" /> : <Skeleton className="h-96" />;
  const groups = pipeline.data?.rule_groups ?? [];
  const stages = draft;

  const update = (index: number, stage: StageDraft) => setDraft(stages.map((current, i) => (i === index ? stage : current)));
  const exclusive = (index: number, flag: string) =>
    setDraft((current) => (current ?? []).map((stage, i) => (i === index ? stage : { ...stage, rules: { ...stage.rules, [flag]: false } })));
  // A new stage goes with the open ones, before the first closed stage.
  const add = () => {
    counter.current += 1;
    const at = stages.findIndex((stage) => stage.group === "closed");
    const fresh: StageDraft = {
      key: `new-${counter.current}`,
      label: "",
      group: "active",
      color: "gray",
      funnel: null,
      stall_days: null,
      probability: 0,
      rules: {},
      deals: 0,
      trashed: 0,
      built_in: false,
    };
    setDraft(at < 0 ? [...stages, fresh] : [...stages.slice(0, at), fresh, ...stages.slice(at)]);
  };
  const missing = missingSopStages(stages);
  const addSop = () => {
    setDraft(withSopStages(stages, missing, () => `new-${(counter.current += 1)}`));
    toast.success(missing.length === 1 ? "Stage added" : `${missing.length} stages added`, { description: "Review them, then save the pipeline." });
  };
  const onSave = async () => {
    const body: StageWrite[] = stages.map(({ id, label, group, color, funnel, stall_days, probability, rules }) => ({
      id: id ?? null,
      label,
      group,
      color,
      funnel,
      stall_days,
      probability,
      rules,
    }));
    try {
      const saved = await save.mutateAsync({ data: { stages: body } });
      commit(drafts(saved) ?? []);
      queryClient.setQueryData(queryKey, saved);
      // The board, the deal page and analytics read stages from their options.
      await queryClient.invalidateQueries({ predicate: (query) => String(query.queryKey[0]).includes("/options") || String(query.queryKey[0]).includes("/analytics") });
      toast.success("Pipeline saved", { description: "The board, deal pages and analytics use it now." });
    } catch (error) {
      toast.error("Couldn't save the pipeline", { description: isApiError(error) ? error.message : undefined });
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <SettingsCard
        title={sales ? "Deal stages" : "Partner deal stages"}
        icon={<Layers aria-hidden className="size-4 text-fg-muted" />}
        status={<Tag>{`${stages.filter((stage) => stage.group === "active").length} open · ${stages.filter((stage) => stage.group === "closed").length} closed`}</Tag>}
        description="Every deal moves through these, in this order. Drag to reorder; open a stage's rules to choose what reps are asked when they move a deal there."
        save={{ dirty, saving: save.isPending, onSave: () => void onSave(), onDiscard: discard, disabled: stages.some((stage) => !stage.label.trim()), label: "Save pipeline" }}
        readOnlyNote={canEdit ? undefined : "Only admins can change the pipeline."}
      >
        <div className="flex flex-col gap-2 px-4 py-3">
          <p className="text-sm text-fg-muted">
            <span className="font-medium text-fg">Stages that need a note:</span> {stages.filter((stage) => stage.rules?.needs_note).map((stage) => stage.label).join(", ") || "none"}. Open a stage's rules to change this.
          </p>
          <SortableList
            items={stages}
            id={(stage) => stage.key}
            disabled={!canEdit}
            onReorder={setDraft}
            render={(stage, index) => (
              <StageRow
                stage={stage}
                groups={groups}
                disabled={!canEdit}
                onChange={(next) => update(index, next)}
                onRemove={() => setDraft(stages.filter((_, i) => i !== index))}
                onExclusive={(flag) => exclusive(index, flag)}
              />
            )}
          />
          {canEdit ? (
            <Button size="sm" variant="ghost" className="self-start" onClick={add}>
              <Plus /> Add stage
            </Button>
          ) : null}
        </div>
      </SettingsCard>
      {/* The sales SOP and engagement rules don't apply to partner deals. */}
      {canEdit && sales ? <SopCheck missing={missing} onAdd={addSop} /> : null}
      {sales ? <EngagementCard canEdit={canEdit} /> : null}
      <SettingsCard title="What each setting does">
        <div className="grid gap-3 px-4 py-3 sm:grid-cols-2">
          {USES.map((use) => (
            <div key={use.title}>
              <p className="text-sm font-medium text-fg">{use.title}</p>
              <p className="text-xs text-fg-muted">{use.text}</p>
            </div>
          ))}
        </div>
      </SettingsCard>
    </div>
  );
}
