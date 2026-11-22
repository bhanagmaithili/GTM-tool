import type { WorkflowChannelDetail } from "@/shared/api/generated/model";
import { formatDay } from "@/shared/lib/format";
import { Badge, Tag } from "@/shared/ui";
import { ApproveSetupButton } from "../sections/ApproveSetupButton";
import { useChannelTemplate } from "../sections/useChannelTemplate";
import { AgentModeRow } from "./AgentModeRow";
import { SectionFrame } from "./SectionFrame";

// Which section of the page an item of either list belongs to (the rail's own ids).
const SECTION_OF_WORD: Record<string, string> = { owner: "People and approval", approver: "People and approval", persona: "People and approval", motion: "People and approval", "at least one step": "Workflow steps", "output goal": "Output goal and schedule", "internal chat space": "Destination and publishing", "audit inputs": "Audit", "fix owner": "Audit", "ai answers monitor": "AI-answers tracking" };
export const sectionOf = (item: string): string => SECTION_OF_WORD[item] ?? (item.split(": ")[0] === "People" ? "People and approval" : item.split(": ")[0]);

function GapList({ label, items, empty, onOpen }: { label: string; items: string[]; empty: string; onOpen?: (sectionId: string) => void }) {
  return (
    <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-3">
      <dt className="w-40 shrink-0 text-fg-muted">{label}</dt>
      <dd className="min-w-0">
        {items.length === 0 ? <span className="text-fg-muted">{empty}</span> : (
          <ul className="flex flex-col gap-0.5">
            {items.map((item) => (
              <li key={item}>{onOpen ? <button type="button" className="break-words text-left text-accent hover:underline" onClick={() => onOpen(sectionOf(item))}>{item}</button> : item}</li>
            ))}
          </ul>
        )}
      </dd>
    </div>
  );
}

/** The landing section: the essentials only. Who is on it, where it stands, whether the new flow is on, what is still missing. Reads what the channel detail already holds, including the next open slot and the latest needs-attention reason; no extra calls. */
export function SummarySection({ data, onOpen }: { data: WorkflowChannelDetail; onOpen?: (sectionId: string) => void }) {
  const ch = data.channel;
  // The approvers are the TEMPLATE's (approver_ids); the channel's older single approver only for a type that has no template.
  const { view } = useChannelTemplate(ch.id);
  const names = (view?.template?.approver_ids ?? []).map((id) => data.people.find((p) => p.id === id)?.name).filter(Boolean) as string[];
  const approver = view?.editable ? names.join(", ") : ch.approver?.name;
  // Two lists. Needed to approve is exactly what the Approve setup button and the slot gate ask for (the server's template_gaps); Recommended is the required spec fields they do not enforce yet: it never greys Approve.
  const needed = ch.template_gaps ?? [];
  const recommended = data.recommended_gaps ?? [];
  const row = (label: string, value: string | undefined, hint?: string) => (
    <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-3">
      <dt className="w-40 shrink-0 text-fg-muted">{label}</dt>
      <dd className="min-w-0 break-words">{value || <span className="text-fg-muted">{hint ?? "Not set"}</span>}</dd>
    </div>
  );
  return (
    <SectionFrame title="Summary">
      <dl className="flex flex-col gap-2">
        {row("Goal", ch.target_label ?? undefined, "No output goal set")}
        {row("Owner or author", ch.owner?.name)}
        {row("Approvers", approver || undefined)}
        <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-3">
          <dt className="w-40 shrink-0 text-fg-muted">Status</dt>
          <dd className="flex min-w-0 flex-wrap items-center gap-2"><Badge tone={ch.status === "active" ? "success" : "neutral"}>{ch.status_label}</Badge>{ch.status_reason ? <span className="text-fg-muted">{ch.status_reason}</span> : null}</dd>
        </div>
        <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-3">
          <dt className="w-40 shrink-0 text-fg-muted">New flow</dt>
          <dd>{ch.new_flow ? <Tag color="green">On</Tag> : <Tag color="gray">Off</Tag>}</dd>
        </div>
        <AgentModeRow view={view} />
        {row("Next slot", data.next_slot_on ? formatDay(data.next_slot_on) : undefined, "No open slot")}
        {row("Last problem", data.last_problem ?? undefined, "None")}
        <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-3">
          <dt className="w-40 shrink-0 text-fg-muted">Setup approval</dt>
          <dd className="min-w-0"><ApproveSetupButton data={data} /></dd>
        </div>
        {row("Steps", view?.editable ? (view.saved ? `${view.template?.steps?.length ?? 0} saved` : "Steps not saved yet: save the steps to count them") : undefined, "Not used by this channel type")}
        {ch.editable ? <>
          <GapList label="Needed to approve" items={needed} empty="Nothing: ready to approve" onOpen={onOpen} />
          <GapList label="Recommended before the first piece publishes" items={recommended} empty="Nothing" onOpen={onOpen} />
        </> : null}
      </dl>
    </SectionFrame>
  );
}
