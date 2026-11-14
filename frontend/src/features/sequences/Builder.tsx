import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import type { SequenceDetail } from "@/shared/api/generated/model";
import { listInstantlyCampaigns } from "@/shared/api/legacyOutreach";
import { Dialog, Segmented } from "@/shared/ui";
import { AddStepMenu, FirstStepCard } from "./AddStepMenu";
import { Connector, FlowStep } from "./FlowStep";
import { PreviewPanel } from "./PreviewPanel";
import { RulesCard } from "./RulesCard";
import { StepEditor } from "./StepEditor";
import { chips, dayNumbers, detailText, newStep, timingText, typeText, type ChoiceId } from "./stepCopy";
import type { DraftSteps } from "./useDraftSteps";
import { useWorkspaceRules } from "./useWorkspaceRules";

const WIDE = "(min-width: 1024px)";

function useWide() {
  const [wide, setWide] = useState(() => window.matchMedia(WIDE).matches);
  useEffect(() => {
    const media = window.matchMedia(WIDE);
    const update = () => setWide(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  return wide;
}

const typing = (target: EventTarget | null) =>
  target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));

interface Props {
  detail: SequenceDetail;
  draft: DraftSteps;
  /** Open the sequence's own sending hours and stop rules. */
  onRules: () => void;
}

/**
 * The builder: one column of steps read top to bottom, a "+" between them, and a panel that edits the selected
 * step or previews the whole thing for one person. Below 1024px the editor opens as a sheet and Preview is a tab.
 */
export function Builder({ detail, draft, onRules }: Props) {
  const wide = useWide();
  const [selected, setSelected] = useState<string | null>(null);
  const [panel, setPanel] = useState<"edit" | "preview">("preview");
  const [phoneView, setPhoneView] = useState<"steps" | "preview">("steps");
  const workspace = useWorkspaceRules(detail);
  const { steps, editing, undo } = draft;
  const campaigns = useQuery({
    queryKey: ["instantly-campaigns"],
    queryFn: listInstantlyCampaigns,
    enabled: steps.some((step) => step.kind === "instantly"),
    staleTime: 5 * 60_000,
    retry: false,
  });
  const days = dayNumbers(steps);
  const index = steps.findIndex((step) => step.key === selected);
  const current = index >= 0 ? steps[index] : null;

  // Cmd/Ctrl+Z takes back the last add, move or delete; typing in a box keeps the box's own undo.
  useEffect(() => {
    if (!editing) return;
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && !event.shiftKey && event.key.toLowerCase() === "z" && !typing(event.target) && undo()) event.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [editing, undo]);

  const select = (key: string) => {
    setSelected(key);
    setPanel("edit");
  };
  const close = () => {
    setSelected(null);
    setPanel("preview");
  };
  const add = (at: number, choice: ChoiceId) => {
    const step = newStep(choice, at, detail.reviewed);
    draft.insert(at, step);
    select(step.key);
  };
  const remove = (key: string) => {
    draft.remove(key);
    if (selected === key) close();
  };
  const campaignName = (id: string | null | undefined) => campaigns.data?.campaigns.find((campaign) => campaign.id === id)?.name;
  const plus = (at: number) =>
    editing ? <AddStepMenu label={at === 0 ? "Add a step at the start" : `Add a step after step ${at}`} reviewed={detail.reviewed} onPick={(choice) => add(at, choice)} /> : undefined;

  const editor = current ? (
    <StepEditor
      steps={steps}
      index={index}
      problems={draft.problems[index] ?? []}
      editable={editing}
      reviewed={Boolean(detail.reviewed)}
      sequenceId={detail.id}
      campaigns={{ data: campaigns.data?.campaigns, failed: campaigns.isError }}
      onChange={(patch) => draft.update(current.key, patch)}
      onRemove={() => remove(current.key)}
      onDone={close}
    />
  ) : null;
  const preview = <PreviewPanel sequenceId={detail.id} savedAt={detail.updated_at} />;

  const flow = (
    <div className="mx-auto flex w-full max-w-xl flex-col">
      <RulesCard own={detail.settings} workspace={workspace} onChange={detail.can_edit ? onRules : undefined} />
      {steps.length ? (
        <ol aria-label="Steps" className="flex flex-col">
          {steps.map((step, i) => (
            <FlowStep
              key={step.key}
              step={step}
              number={i + 1}
              total={steps.length}
              day={days[i]}
              timing={timingText(step, i)}
              type={typeText(step)}
              detail={step.kind === "instantly" && campaignName(step.instantly_campaign_id) ? `“${campaignName(step.instantly_campaign_id)}”` : detailText(steps, i)}
              chips={chips(step)}
              problems={draft.problems[i] ?? []}
              selected={step.key === selected}
              editable={editing}
              before={<Connector>{plus(i)}</Connector>}
              onSelect={() => select(step.key)}
              onMove={(by) => draft.move(step.key, by)}
              onDuplicate={() => draft.duplicate(step.key)}
              onRemove={() => remove(step.key)}
            />
          ))}
        </ol>
      ) : editing ? (
        <>
          <Connector />
          <FirstStepCard reviewed={detail.reviewed} onPick={(choice) => add(0, choice)} />
        </>
      ) : (
        <p className="mt-4 text-sm text-fg-muted">This version has no steps.</p>
      )}
      {steps.length ? (
        <>
          <Connector>{plus(steps.length)}</Connector>
          <p className="self-center rounded-full border border-line px-3 py-1 text-xs text-fg-muted">End · people who get here are marked finished</p>
        </>
      ) : null}
    </div>
  );

  if (!wide) {
    return (
      <div className="flex flex-col gap-4 px-4 py-4">
        <Segmented
          label="Show"
          value={phoneView}
          onChange={setPhoneView}
          options={[
            { value: "steps", label: "Steps" },
            { value: "preview", label: "Preview" },
          ]}
          className="self-start"
        />
        {phoneView === "steps" ? flow : <div className="-mx-4">{preview}</div>}
        <Dialog open={Boolean(editor)} onOpenChange={(open) => !open && close()} side="right" title={current ? `Step ${index + 1}` : ""}>
          <div className="-mx-5">{editor}</div>
        </Dialog>
      </div>
    );
  }
  const editingNow = panel === "edit" && editor;
  return (
    <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_minmax(22rem,28rem)]">
      <div className="min-w-0 px-6 py-5">{flow}</div>
      <aside
        aria-label={editingNow ? "Edit step" : "Preview"}
        className="border-l border-line"
        onKeyDown={(event) => {
          // Escape closes the editor, unless a menu or list inside it took the key first.
          if (event.key === "Escape" && editingNow && !event.defaultPrevented) close();
        }}
      >
        <div className="sticky top-0 flex max-h-dvh flex-col">
          <div className="flex h-11 shrink-0 items-center justify-between gap-2 border-b border-line px-4">
            {editor ? (
              <Segmented
                label="Panel"
                value={editingNow ? "edit" : "preview"}
                onChange={setPanel}
                options={[
                  { value: "edit", label: "Edit step" },
                  { value: "preview", label: "Preview" },
                ]}
              />
            ) : (
              <h2 className="text-sm font-medium text-fg">See how it plays out</h2>
            )}
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto">{editingNow ? editor : preview}</div>
        </div>
      </aside>
    </div>
  );
}
