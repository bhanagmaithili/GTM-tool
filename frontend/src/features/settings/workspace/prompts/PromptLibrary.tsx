import { useQueryClient } from "@tanstack/react-query";
import { slug } from "@/features/settings/anchors";
import { ExternalLink } from "lucide-react";
import { useState } from "react";

import { activatePromptVersion, getGetPromptLibraryQueryKey, savePromptVersion, useGetPromptFlowcharts, useGetPromptLibrary } from "@/shared/api/generated/prompts/prompts";
import type { PromptEntry, PromptLibrary as Library } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDateTime } from "@/shared/lib/format";
import { Badge, Button, Dialog, ErrorState, Field, Input, Select, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

const GROUPS: [string, string][] = [["deal", "Deal cycle"], ["replies", "Replies"], ["campaign", "Campaigns"]];

function Versions({ entry, editable, onChanged }: { entry: PromptEntry; editable: boolean; onChanged: (next: Library) => void }) {
  return (
    <div className="overflow-x-auto" data-tour="prompt-performance">
      <table className="w-full min-w-[34rem] text-left text-xs">
        <thead className="text-fg-muted">
          <tr>
            {["Version", "Sent", "Replied", "Positive", "Meetings", "Hours to reply", ""].map((label) => (
              <th key={label} className="py-1 pr-3 font-medium">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line-subtle text-fg">
          {entry.versions.map((row) => (
            <tr key={row.version}>
              <td className="py-1.5 pr-3">
                <span className="flex flex-wrap items-center gap-1.5">
                  {row.version} {row.status === "active" ? <Badge tone="success">Active</Badge> : row.status === "draft" ? <Badge tone="neutral">Draft</Badge> : null}
                </span>
                <span className="block max-w-56 break-words text-fg-muted">
                  {row.change_note}
                  {row.by ? `, ${row.by.name}` : ""}
                  {row.at ? `, ${formatDateTime(row.at)}` : ""}
                </span>
              </td>
              <td className="py-1.5 pr-3 tabular-nums">{row.performance.sent}</td>
              <td className="py-1.5 pr-3 tabular-nums">{row.performance.replied}</td>
              <td className="py-1.5 pr-3 tabular-nums">{row.performance.positive_replies}</td>
              <td className="py-1.5 pr-3 tabular-nums">{row.performance.meetings_booked}</td>
              <td className="py-1.5 pr-3 tabular-nums">{row.performance.avg_hours_to_reply ?? "—"}</td>
              <td className="py-1.5">
                {editable && row.status !== "active" ? (
                  <Button size="sm" variant="ghost" onClick={() => void activatePromptVersion(entry.key, row.version).then(onChanged, (error) => toast.error(isApiError(error) ? error.message : "That didn't work"))}>
                    Make active
                  </Button>
                ) : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Editor({ entry, editable, onClose, onChanged }: { entry: PromptEntry; editable: boolean; onClose: () => void; onChanged: (next: Library) => void }) {
  const active = entry.versions.find((row) => row.status === "active") ?? entry.versions[0];
  const [text, setText] = useState(active?.text ?? "");
  const [example, setExample] = useState(active?.example_output ?? "");
  const [note, setNote] = useState("");
  const [status, setStatus] = useState<"active" | "draft">("active");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      onChanged(await savePromptVersion(entry.key, { text, samples: active?.samples ?? [], example_output: example || null, change_note: note, status }));
      toast.success(status === "active" ? "New version live. The next draft uses it." : "Saved as a draft");
      onClose();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open
      side="right"
      onOpenChange={(open) => !open && onClose()}
      title={entry.title}
      description={entry.purpose}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Close
          </Button>
          {editable ? (
            <Button variant="primary" disabled={busy || note.trim().length < 3 || !text.trim() || text === active?.text} data-tour="prompt-save" onClick={() => void save()}>
              Save a new version
            </Button>
          ) : null}
        </>
      }
    >
      <div className="flex flex-col gap-4 text-sm">
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
          <dt className="text-fg-muted">Key</dt>
          <dd className="break-all text-fg">{entry.key}</dd>
          <dt className="text-fg-muted">Step</dt>
          <dd className="text-fg">
            {entry.flowchart_url ? (
              <a href={entry.flowchart_url} target="_blank" rel="noreferrer" aria-label={`${entry.step}: open the ${entry.flowchart_title} flowchart`} className="inline-flex items-center gap-1 hover:underline">
                {entry.step} <ExternalLink aria-hidden className="size-3" />
              </a>
            ) : (
              entry.step
            )}
          </dd>
          <dt className="text-fg-muted">Channel</dt>
          <dd className="text-fg">{entry.channel}</dd>
          <dt className="text-fg-muted">Sender</dt>
          <dd className="text-fg">{entry.sender}</dd>
        </dl>
        <Field label="The prompt">
          <Textarea data-tour="prompt-text" rows={10} value={text} disabled={!editable} onChange={(event) => setText(event.target.value)} />
        </Field>
        <Field label="Example output">
          <Textarea rows={4} value={example} disabled={!editable} onChange={(event) => setExample(event.target.value)} />
        </Field>
        {editable ? (
          <span className="flex flex-wrap items-end gap-2">
            <Field label="What changed, and why" className="min-w-0 flex-1 basis-56">
              <Input data-tour="prompt-note" value={note} onChange={(event) => setNote(event.target.value)} />
            </Field>
            <Field label="Status">
              <Select aria-label="Status" className="w-28" value={status} onChange={(event) => setStatus(event.target.value as "active" | "draft")}>
                <option value="active">Active</option>
                <option value="draft">Draft</option>
              </Select>
            </Field>
          </span>
        ) : null}
        <Versions entry={entry} editable={editable} onChanged={onChanged} />
      </div>
    </Dialog>
  );
}

/** The two flowcharts the deal prompts link to, drawn on the server. They load on their own, as the first drawing takes a few seconds. */
function Flowcharts() {
  const query = useGetPromptFlowcharts();
  const charts = query.data?.charts ?? [];
  return (
    <SettingsCard tour="prompts-flowcharts" title="How the deal cycle runs" description="Where each deal prompt fits.">
      {query.isLoading ? <Skeleton className="m-4 h-10" /> : null}
      <div className="divide-y divide-line-subtle text-sm">
        {charts.map((chart) => (
          <details key={chart.key} className="px-4 py-2.5">
            <summary className="cursor-pointer font-medium text-fg">{chart.title}</summary>
            {chart.image ? (
              <div className="mt-2 overflow-x-auto rounded-md border border-line">
                <img src={chart.image} alt={`${chart.title} flowchart`} loading="lazy" className="h-auto w-full min-w-[40rem]" />
              </div>
            ) : (
              <p className="mt-2 break-words text-xs text-fg-muted">{chart.error}</p>
            )}
            <a href={chart.source_url} target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-1 text-xs text-fg-muted hover:underline">
              Open the source <ExternalLink aria-hidden className="size-3" />
            </a>
          </details>
        ))}
      </div>
    </SettingsCard>
  );
}

/** Every message and document agents write, with versions and how each did (spec 33.9). */
export function PromptLibrary({ canEdit }: { canEdit: boolean }) {
  const queryClient = useQueryClient();
  const query = useGetPromptLibrary();
  const [open, setOpen] = useState<string | null>(null);
  if (query.isLoading) return <Skeleton className="h-64" />;
  if (query.error || !query.data) return <ErrorState title="The prompts didn't load" />;
  const editable = canEdit && query.data.can_edit;
  const changed = (next: Library) => queryClient.setQueryData(getGetPromptLibraryQueryKey(), next);
  const entry = query.data.prompts.find((item) => item.key === open);
  return (
    <>
      <Flowcharts />
      {GROUPS.map(([group, label]) => (
        <SettingsCard key={group} tour={`prompts-${group}`} title={label}>
          <ul className="divide-y divide-line-subtle text-sm">
            {query.data.prompts.filter((item) => item.group === group).map((item, index) => (
              <li key={item.key} data-setting={slug(item.title)} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5">
                <span className="min-w-0 flex-1 basis-56">
                  <span className="block break-words font-medium text-fg">{item.title}</span>
                  <span className="block break-words text-xs text-fg-muted">
                    {item.key}, {item.step}
                  </span>
                </span>
                <Tag>v{item.active_version}</Tag>
                <Button size="sm" data-tour={`prompt-open-${group}-${index}`} onClick={() => setOpen(item.key)}>
                  Open
                </Button>
              </li>
            ))}
          </ul>
        </SettingsCard>
      ))}
      {entry ? <Editor key={entry.key} entry={entry} editable={editable} onClose={() => setOpen(null)} onChanged={changed} /> : null}
    </>
  );
}
