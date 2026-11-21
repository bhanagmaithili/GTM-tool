import type { PersonRef, WorkflowChannelDetail, WorkflowStep } from "@/shared/api/generated/model";
import { Skeleton } from "@/shared/ui";
import { SectionSteps } from "../sections/SectionSteps";
import { useChannelTemplate } from "../sections/useChannelTemplate";
import { StepsEditor } from "../StepsEditor";
import type { TemplatePatchHandler } from "./templatePatch";

/** The Workflow steps body. A channel whose type the template API accepts (Piece, AI answers, Community answer) gets the template steps; every other type keeps the step list it always had, saved the same way with the page's Save. */
export function StepsBlock({ data, readOnly, steps, onSteps, people, onPatch, resetKey }: { data: WorkflowChannelDetail; readOnly: boolean; steps: WorkflowStep[] | null; onSteps: (s: WorkflowStep[]) => void; people: PersonRef[]; onPatch?: TemplatePatchHandler; resetKey?: number }) {
  const { view, query } = useChannelTemplate(data.channel.id);
  if (query.isPending) return <Skeleton className="h-40 w-full" />;
  if (view?.editable) return <SectionSteps data={data} readOnly={readOnly} onPatch={onPatch} resetKey={resetKey} />;
  return <StepsEditor steps={steps ?? data.steps} onChange={onSteps} people={people} readOnly={readOnly} />;
}
