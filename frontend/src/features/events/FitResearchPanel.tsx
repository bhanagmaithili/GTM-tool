import { useMemo, useState } from "react";

import type { FitResearch } from "@/shared/api/generated/model";
import { formatDateTime } from "@/shared/lib/format";
import { Badge, Select, type BadgeTone } from "@/shared/ui";
import { humanise } from "./logistics/shared";

const VERDICT: Record<string, { label: string; tone: BadgeTone }> = { go: { label: "Go", tone: "success" }, go_small: { label: "Go small", tone: "accent" }, skip: { label: "Skip", tone: "neutral" }, not_enough_evidence: { label: "Not enough evidence", tone: "warning" } };
const EVIDENCE: Record<string, string> = { named_person: "Named person", designation: "Job title", company_only: "Company only", logo_wall_only: "Logo wall only", audience_profile_only: "Audience profile only" };
const CONFIDENCE: Record<string, string> = { high: "High confidence", medium: "Medium confidence", low: "Low confidence" };
const ALL = "all";

function gateText(value: number | null | undefined, target: number | null | undefined, small: number | null | undefined, note: string | null | undefined): string {
  const shown = value === null || value === undefined ? "No figure yet" : value.toLocaleString();
  const needs = target !== null && target !== undefined ? ` (Go needs ${target.toLocaleString()}${small !== null && small !== undefined ? `, Go small ${small.toLocaleString()}` : ""})` : "";
  return `${shown}${needs}${note ? `, ${note}` : ""}`;
}

const KIND: Record<string, string> = { target_but_set_aside: "Target in the research, set aside in the CRM", excluded_but_in_play: "Left out by the research, in play in the CRM" };

function Lines({ title, items }: { title: string; items: string[] | undefined }) {
  if (!items?.length) return null;
  return <div className="min-w-0"><h4 className="text-xs font-medium text-fg-muted">{title}</h4><ul className="mt-1 list-disc pl-5 text-xs">{items.map((t, i) => <li key={`${i}-${t}`} className="min-w-0 break-words">{t}</li>)}</ul></div>;
}

/** The research agent's fit summary for an event: verdict and why, the gates, the evidence mix, the researched companies (filterable) and the sources. Read only. */
export function FitResearchPanel({ fit }: { fit: FitResearch }) {
  const [evidence, setEvidence] = useState(ALL);
  const [icp, setIcp] = useState(ALL);
  const [status, setStatus] = useState(ALL);
  const companies = useMemo(() => fit.companies ?? [], [fit.companies]);
  const options = (pick: (c: (typeof companies)[number]) => string | null | undefined) => [...new Set(companies.map(pick).filter((x): x is string => Boolean(x)))].sort();
  const shown = useMemo(
    () => companies.filter((c) => (evidence === ALL || c.evidence === evidence) && (icp === ALL || c.icp_verdict === icp) && (status === ALL || c.crm_status === status)),
    [companies, evidence, icp, status],
  );
  if (fit.usable === false) {
    return (
      <div className="flex min-w-0 flex-col gap-2" data-testid="fit-no-result">
        <div className="flex min-w-0 flex-wrap items-center gap-2"><Badge tone="warning">No usable result</Badge></div>
        <p className="min-w-0 text-sm break-words text-fg-muted">The research came back with no companies and no reason, so it probably did not run. Nothing is decided from it and it does not count as a fit summary. Run the fit check again.</p>
      </div>
    );
  }
  const verdict = fit.verdict ? VERDICT[fit.verdict] : undefined;
  const mix = Object.entries(fit.evidence_mix ?? {}).filter(([, n]) => n > 0);
  return (
    <div className="flex min-w-0 flex-col gap-4" data-testid="fit-research">
      {fit.own_commitment ? <p role="note" className="min-w-0 rounded-md border border-accent/40 bg-accent/10 px-3 py-2 text-sm break-words" data-testid="fit-own">Beacon at this event: {fit.own_commitment}</p> : null}
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        {verdict ? <Badge tone={verdict.tone}>{verdict.label}</Badge> : <Badge tone="neutral">No verdict</Badge>}
        {fit.confidence ? <span className="text-xs text-fg-muted">{CONFIDENCE[fit.confidence] ?? humanise(fit.confidence)}</span> : null}
        {fit.complete === false ? <Badge tone="warning">Partial</Badge> : null}
        <p className="min-w-0 flex-1 break-words text-sm">{fit.why ?? "The agent gave no reason."}</p>
      </div>
      {fit.verdict === "not_enough_evidence" ? <p className="text-sm text-fg-muted" data-testid="fit-no-decision">The agent could not find enough evidence to say. A decision still needs a person's call.</p> : null}
      {fit.research_verdict && fit.research_verdict !== fit.verdict ? <p className="text-xs text-fg-muted" data-testid="fit-research-said">The research agent said {VERDICT[fit.research_verdict]?.label ?? humanise(fit.research_verdict)}; the CRM's own figures, against the thresholds in Settings, make it {verdict?.label ?? "no verdict"}.</p> : null}
      {fit.complete === false ? <p className="text-xs text-fg-muted" data-testid="fit-partial">The research is partial: the agent did not finish. Read it as a first look; nothing is decided from it by itself.</p> : null}
      {fit.audience_profile ? <p className="min-w-0 text-xs break-words text-fg-muted">Audience: {fit.audience_profile}</p> : null}
      <div className="min-w-0">
        <h4 className="text-xs font-medium text-fg-muted">Gates</h4>
        <table className="mt-1 w-full min-w-0 text-left text-sm"><tbody className="divide-y divide-line-subtle">
          {(fit.gates ?? []).map((g) => <tr key={g.key}><th scope="row" className="min-w-0 py-1.5 pr-2 font-normal break-words">{g.label}</th><td className="py-1.5 text-fg-muted tabular-nums break-words">{gateText(g.value, g.target, g.small_target, g.note)}</td></tr>)}
        </tbody></table>
      </div>
      {(fit.conflicts ?? []).length ? (
        <div className="min-w-0" data-testid="fit-conflicts">
          <h4 className="text-xs font-medium text-fg-muted">Conflicts ({(fit.conflicts ?? []).length})</h4>
          <ul className="mt-1 flex min-w-0 flex-col divide-y divide-line-subtle rounded-md border border-line-subtle">
            {(fit.conflicts ?? []).map((c, i) => <li key={`${c.domain ?? c.name}-${i}`} className="min-w-0 px-3 py-2"><p className="break-words text-sm font-medium">{c.name ?? c.domain}</p><p className="break-words text-xs text-fg-muted">{KIND[c.kind] ?? humanise(c.kind)}: {c.crm}</p></li>)}
          </ul>
        </div>
      ) : null}
      <div className="min-w-0">
        <h4 className="text-xs font-medium text-fg-muted">Evidence mix</h4>
        {mix.length ? <ul className="mt-1 flex flex-wrap gap-2">{mix.map(([k, n]) => <li key={k}><Badge tone="neutral">{EVIDENCE[k] ?? humanise(k)}: {n.toLocaleString()}</Badge></li>)}</ul> : <p className="mt-1 text-sm text-fg-muted">The agent gave no evidence tally.</p>}
      </div>
      <div className="min-w-0" data-testid="fit-research-companies">
        <h4 className="text-xs font-medium text-fg-muted">Companies ({shown.length} of {companies.length})</h4>
        <div className="mt-1 flex flex-wrap gap-2">
          <Select aria-label="Filter by evidence" className="w-auto min-w-40" value={evidence} onChange={(e) => setEvidence(e.target.value)}><option value={ALL}>All evidence</option>{options((c) => c.evidence).map((k) => <option key={k} value={k}>{EVIDENCE[k] ?? humanise(k)}</option>)}</Select>
          <Select aria-label="Filter by ICP verdict" className="w-auto min-w-40" value={icp} onChange={(e) => setIcp(e.target.value)}><option value={ALL}>All ICP verdicts</option>{options((c) => c.icp_verdict).map((k) => <option key={k} value={k}>{humanise(k)}</option>)}</Select>
          <Select aria-label="Filter by CRM status" className="w-auto min-w-40" value={status} onChange={(e) => setStatus(e.target.value)}><option value={ALL}>All CRM statuses</option>{options((c) => c.crm_status).map((k) => <option key={k} value={k}>{humanise(k)}</option>)}</Select>
        </div>
        {shown.length ? (
          <ul className="mt-2 flex min-w-0 flex-col divide-y divide-line-subtle rounded-md border border-line-subtle">
            {shown.map((c, i) => (
              <li key={`${c.domain ?? c.name}-${i}`} className="min-w-0 px-3 py-2">
                <p className="break-words text-sm font-medium">{c.name ?? c.domain ?? "Unnamed company"}</p>
                <p className="break-words text-xs text-fg-muted">{[c.role ? humanise(c.role) : null, c.edition ? String(c.edition) : null, c.evidence ? EVIDENCE[c.evidence] ?? humanise(c.evidence) : null, c.icp_verdict ? `ICP ${humanise(c.icp_verdict)}` : null, c.persona_match ? `Persona ${humanise(c.persona_match)}` : null, c.in_crm === true ? "In the CRM" : c.in_crm === false ? "Not in the CRM" : null, c.crm_status ? humanise(c.crm_status) : null].filter(Boolean).join(" · ")}</p>
                {c.in_crm ? <p className="break-words text-xs text-fg-muted" data-testid="fit-company-crm">{[c.crm_tier1 ? "Tier 1" : c.crm_abm_tier ? `ABM ${c.crm_abm_tier}` : null, c.crm_deal_stage ? `Deal: ${humanise(c.crm_deal_stage)}${c.crm_deal_owner ? ` (${c.crm_deal_owner})` : ""}` : null, c.crm_owner ? `Owner ${c.crm_owner}` : null, c.crm_not_a_fit ? "Not a fit" : null, c.crm_do_not_target ? "Do not target" : null, c.crm_do_not_contact ? "Do not contact" : null, c.crm_recotap_tier ? `Recotap ${c.crm_recotap_tier}${c.crm_recotap_score ? ` ${c.crm_recotap_score}` : ""}` : null, c.logo_wall ? "Logo wall only" : null].filter(Boolean).join(" · ")}</p> : null}
                {c.reason ? <p className="break-words text-xs text-fg-muted">{c.reason}</p> : null}
                {c.titles?.length ? <p className="break-words text-xs text-fg-muted">{c.titles.join(", ")}</p> : null}
                {c.source_url && /^https?:\/\//i.test(c.source_url) ? <a href={c.source_url} target="_blank" rel="noreferrer noopener" className="text-xs text-accent hover:underline">Source</a> : null}
              </li>
            ))}
          </ul>
        ) : <p className="mt-2 text-sm text-fg-muted">{companies.length ? "No company matches these filters." : "The agent named no companies."}</p>}
      </div>
      <Lines title="Competitors at the event" items={fit.competitors_present} />
      <Lines title="Gaps in the research" items={fit.gaps} />
      <Lines title="Issues" items={fit.issues} />
      {(fit.sources ?? []).length ? (
        <div className="min-w-0"><h4 className="text-xs font-medium text-fg-muted">Sources</h4>
          <ul className="mt-1 flex flex-col gap-0.5 text-xs">{(fit.sources ?? []).map((s) => <li key={s.url} className="min-w-0 break-words"><a href={s.url} target="_blank" rel="noreferrer noopener" className="text-accent hover:underline">{s.title ?? s.url}</a></li>)}</ul></div>
      ) : null}
      {fit.scored_at ? <p className="text-xs text-fg-muted">Run {formatDateTime(fit.scored_at)}{fit.source === "intake" ? ", arrived with the suggested event" : ""}. A draft to read: it adds no accounts and sends nothing.</p> : null}
    </div>
  );
}
