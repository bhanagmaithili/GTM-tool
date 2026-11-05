import { GraduationCap, Play, Wand2 } from "lucide-react";
import { useState } from "react";

import { useGetTraining } from "@/shared/api/generated/training/training";
import type { TrainingHome } from "@/shared/api/generated/model";
import { formatDate, formatDateTime } from "@/shared/lib/format";
import { Button, Dialog, ErrorState, IconMark, Page, PageHeader, Select, Skeleton, Tag } from "@/shared/ui";
import { EARLIER_VERSIONS, guideOf, SIMULATIONS } from "./catalog";
import { useTraining } from "./TrainingProvider";
import type { Simulation } from "./types";

const STATUS: Record<string, string> = { not_started: "Not started", in_progress: "In progress", completed: "Completed" };

function SimulationCard({ simulation, home, runId }: { simulation: Simulation; home: TrainingHome; runId?: string }) {
  const { run, starting } = useTraining();
  const [reading, setReading] = useState(false);
  const status = home.statuses.find((item) => item.simulation_id === simulation.id);
  const id = runId ?? simulation.id;
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm" data-tour={`training-${simulation.id}`}>
      <span className="min-w-0 flex-1 basis-64">
        <span className="block font-medium break-words text-fg">{simulation.title}</span>
        <span className="block break-words text-xs text-fg-muted">
          {simulation.duration_min} min · {simulation.personas.join(", ")} · {simulation.release} · {STATUS[status?.status ?? "not_started"]}
          {status?.completed_at ? ` ${formatDate(status.completed_at)}` : ""}
        </span>
      </span>
      <span className="flex flex-wrap gap-1.5">
        <Button size="sm" variant="ghost" onClick={() => setReading(true)}>
          Read
        </Button>
        <Button size="sm" disabled={starting} onClick={() => void run(id, "show_me")}>
          <Play aria-hidden className="size-3.5" /> Show me
        </Button>
        <Button size="sm" variant="primary" disabled={starting} onClick={() => void run(id, "let_me_try")}>
          <Wand2 aria-hidden className="size-3.5" /> Let me try
        </Button>
      </span>
      <Dialog open={reading} onOpenChange={setReading} title={simulation.title} description={simulation.summary} footer={<Button onClick={() => setReading(false)}>Close</Button>}>
        <ol className="flex list-decimal flex-col gap-2 pl-5 text-sm text-fg">
          {guideOf(simulation).map((line, index) => (
            <li key={index} className="break-words">
              {line}
            </li>
          ))}
        </ol>
      </Dialog>
    </li>
  );
}

/** Every simulation, and what changed in each release (spec 32.5). */
export default function TrainingLibraryPage() {
  const query = useGetTraining();
  const [persona, setPersona] = useState("");
  const [feature, setFeature] = useState("");
  const [release, setRelease] = useState("");
  // Partnerships' own walkthroughs are only for the partnerships team, like its pages (spec 46.1).
  const partner = Boolean(query.data?.personas.includes("partner"));
  const listed = SIMULATIONS.filter((simulation) => partner || !simulation.personas.every((name) => name === "partner"));
  const features = [...new Set(listed.map((simulation) => simulation.feature))].sort();
  const releases = [...new Set(listed.map((simulation) => simulation.release))].sort();
  const shown = listed.filter((simulation) => (!persona || simulation.personas.includes(persona)) && (!feature || simulation.feature === feature) && (!release || simulation.release === release));
  return (
    <Page>
      <PageHeader icon={<IconMark><GraduationCap /></IconMark>} title="Training" description="Short walkthroughs on the real screens with made-up data. Nothing you do in them is saved or sent." />
      <div className="flex flex-col gap-5 overflow-y-auto px-4 pt-4 pb-24 md:px-6">
        {query.isLoading ? <Skeleton className="h-64" /> : null}
        {query.error ? <ErrorState title="Training didn't load" /> : null}
        {query.data ? (
          <>
            <div className="flex flex-wrap gap-2">
              <Select aria-label="Who it's for" value={persona} onChange={(event) => setPersona(event.target.value)} className="w-40">
                <option value="">Everyone</option>
                {["annie", "ae", "sdr", "admin", ...(partner ? ["partner"] : [])].map((name) => (
                  <option key={name} value={name}>
                    {name === "annie" ? "Annie" : name === "admin" ? "Admin" : name === "partner" ? "Partnerships" : name.toUpperCase()}
                  </option>
                ))}
              </Select>
              <Select aria-label="Feature" value={feature} onChange={(event) => setFeature(event.target.value)} className="w-48">
                <option value="">All features</option>
                {features.map((name) => (
                  <option key={name} value={name}>
                    {name.replace(/_/g, " ")}
                  </option>
                ))}
              </Select>
              <Select aria-label="Release" value={release} onChange={(event) => setRelease(event.target.value)} className="w-36">
                <option value="">All releases</option>
                {releases.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </Select>
            </div>
            <section aria-label="Simulations">
              <ul className="divide-y divide-line-subtle rounded-lg border border-line">
                {shown.map((simulation) => (
                  <SimulationCard key={simulation.id} simulation={simulation} home={query.data} />
                ))}
              </ul>
            </section>
            {EARLIER_VERSIONS.length ? (
              <section aria-label="Earlier versions" className="flex flex-col gap-2">
                <h2 className="text-sm font-semibold text-fg">Earlier versions</h2>
                <ul className="divide-y divide-line-subtle rounded-lg border border-line">
                  {EARLIER_VERSIONS.map((simulation) => (
                    <SimulationCard key={`${simulation.id}@${simulation.version}`} simulation={{ ...simulation, title: `${simulation.title} (older screens)` }} home={query.data} runId={`${simulation.id}@${simulation.version}`} />
                  ))}
                </ul>
              </section>
            ) : null}
            <section aria-label="Releases" className="flex flex-col gap-2">
              <h2 className="text-sm font-semibold text-fg">Releases</h2>
              <ul className="divide-y divide-line-subtle rounded-lg border border-line">
                {query.data.releases.map((item) => (
                  <li key={item.id} className="flex flex-col gap-1 px-4 py-3 text-sm">
                    <span className="flex flex-wrap items-center gap-2 font-medium text-fg">
                      {item.version} {item.title} {item.required ? <Tag color="orange">Required</Tag> : null}
                    </span>
                    <span className="text-xs text-fg-muted">
                      {formatDateTime(item.released_at)}
                      {item.required_by ? `, by ${formatDate(item.required_by)}` : ""}
                    </span>
                    {/* Someone who's both an admin and Annie has the same note under each, and reads it once. */}
                    {[...new Set(query.data.personas.map((who) => item.notes[who]).filter(Boolean))].map((note) => (
                      <p key={note} className="break-words text-fg-muted">{note}</p>
                    ))}
                  </li>
                ))}
              </ul>
            </section>
          </>
        ) : null}
      </div>
    </Page>
  );
}
