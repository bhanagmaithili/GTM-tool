import type { SourcedAccountDetail } from "@/shared/api/generated/model";
import { Badge, Tag } from "@/shared/ui";
import { asList, asRecord, asSignal, NEGATIVE_SIGNALS, POSITIVE_SIGNALS, scoreColor, signalsOf, webUrl, type SignalItem } from "./evidence";
import { ReviewHistory, PastContextBlock } from "./EvidenceHistory";
import { Fact, NONE, Section, SignalList, Source } from "./EvidenceParts";
import { Careers, Funding, Implementation, Revenue, Size } from "./EvidenceSections";
import { LinkedText } from "./LinkedText";
import { PartnerEvidence } from "./PartnerEvidence";
import { AccountComments } from "./ReviewThread";
import { tierColor, verdictTone } from "./runLabels";

function Scores({ research, name, score }: { research: Record<string, unknown>; name: string; score: number | null }) {
  const drivers = asList(asRecord(asRecord(research.score_breakdown)[name]).drivers);
  return (
    <div className="min-w-0 text-sm">
      <p className="text-xs text-fg-muted">{name === "icp_fit" ? "ICP fit" : "Intent"}</p>
      {score !== null ? <Tag color={scoreColor(score)} className="tabular-nums">{score}/10</Tag> : <span className="text-fg-subtle">Not scored</span>}
      {drivers.length ? (
        <ul className="mt-1 flex flex-col gap-0.5 text-xs text-fg-muted">
          {drivers.map((driver, index) => (
            <li key={index} className="break-words">
              {String(driver)}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function SignalColumns({ research, group, columns }: { research: Record<string, unknown>; group: "positive_signals" | "negative_signals"; columns: [string, string][] }) {
  return (
    <div className="grid gap-x-4 gap-y-3 sm:grid-cols-2 lg:grid-cols-5">
      {columns.map(([key, label]) => (
        <div key={key} className="min-w-0">
          <p className="mb-1 text-xs font-medium text-fg">{label}</p>
          <SignalList items={signalsOf(research, group, key)} limit={3} />
        </div>
      ))}
    </div>
  );
}

/** Everything behind one row, in the order a reviewer decides: the verdict, why, then the evidence for each claim. */
export function EvidenceDetails({ account }: { account: SourcedAccountDetail }) {
  const research = account.research;
  const legacySignals = asList(research.key_signals).map(asSignal).filter((item): item is SignalItem => item !== null);
  const anyNegative = account.negative_signal_count > 0;
  const sources = asList(research.sources).map(webUrl).filter((url): url is string => url !== null);
  return (
    <div className="min-w-0">
      <AccountComments comments={account.thread} />
      <Section title="Verdict and scores">
        <div className="mb-2 flex flex-wrap items-center gap-1.5">
          {account.verdict ? <Badge tone={verdictTone(account.verdict)}>{account.verdict}</Badge> : null}
          {account.tier ? <Tag color={tierColor(account.tier)}>Tier {account.tier}</Tag> : null}
          <Tag>{account.motion}</Tag>
          {account.fit_type ? <Tag>{account.fit_type}</Tag> : null}
          {account.money_band ? <Tag color={account.money_bar_met === false ? "amber" : "gray"}>{account.money_band}</Tag> : null}
        </div>
        {account.reason ? <p className="mb-2 text-sm break-words"><LinkedText text={account.reason} /></p> : null}
        <div className="grid gap-x-4 gap-y-2 sm:grid-cols-3">
          <Scores research={research} name="icp_fit" score={account.icp_fit} />
          <Scores research={research} name="intent" score={account.intent} />
          <div className="min-w-0 text-sm">
            <p className="text-xs text-fg-muted">Confidence</p>
            <p>{account.confidence ?? "—"}</p>
            {research.confidence_reason ? <p className="text-xs break-words text-fg-muted"><LinkedText text={String(research.confidence_reason)} /></p> : null}
          </div>
        </div>
      </Section>
      {account.section === "partner" ? <PartnerEvidence research={research} /> : null}
      <Section title="Why it fits">
        <dl className="grid gap-x-4 gap-y-2 sm:grid-cols-2 lg:grid-cols-3">
          <Fact label="ICP">{account.icp_why}</Fact>
          <Fact label="Intent">{account.intent_why}</Fact>
          <Fact label="Core system of record">{account.core_sor}</Fact>
          <Fact label="Category">{account.category}</Fact>
          <Fact label="HQ">{account.hq}</Fact>
          <Fact label="Region">{account.region}</Fact>
        </dl>
      </Section>
      <Section title="Revenue">
        <Revenue account={account} research={research} />
      </Section>
      <Section title="Funding and ownership">
        <Funding research={research} />
      </Section>
      <Section title="Size and PS team">
        <Size research={research} />
      </Section>
      <Section title="Implementation">
        <Implementation research={research} />
      </Section>
      <Section title="Positive signals">{legacySignals.length && !research.positive_signals ? <SignalList items={legacySignals} /> : <SignalColumns research={research} group="positive_signals" columns={POSITIVE_SIGNALS} />}</Section>
      <Section title="Negative signals" tone={anyNegative ? "pink" : undefined}>
        <SignalColumns research={research} group="negative_signals" columns={NEGATIVE_SIGNALS} />
      </Section>
      <Section title="Careers">
        <Careers research={research} />
      </Section>
      <Section title="People to reach">
        <dl className="grid gap-x-4 gap-y-2 sm:grid-cols-2">
          <Fact label="Target titles">{account.personas.length ? account.personas.join(", ") : <span className="text-fg-subtle">None observed</span>}</Fact>
          <Fact label="Lead package">{account.lead_package}</Fact>
        </dl>
      </Section>
      <PastContextBlock account={account} research={research} />
      <Section title="Sources">
        {sources.length ? (
          <ul className="flex flex-col gap-0.5 text-sm">
            {sources.map((url) => (
              <li key={url} className="min-w-0 truncate">
                <Source url={url} />
              </li>
            ))}
          </ul>
        ) : (
          NONE
        )}
      </Section>
      <ReviewHistory account={account} />
    </div>
  );
}
