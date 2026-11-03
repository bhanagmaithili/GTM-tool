import { Tag } from "@/shared/ui";
import { asList, asRecord } from "./evidence";
import { Fact, Section, Source } from "./EvidenceParts";

/** What partner research found (spec 46.6): the kind of partner, the platforms it implements, and its practice.
 *  Approving and assigning the row carries them onto the partner account's tags. */
export function PartnerEvidence({ research }: { research: Record<string, unknown> }) {
  const types = asList(research.partner_types).map(String).filter(Boolean);
  const platforms = asList(research.platforms).map(asRecord).filter((item) => item.platform);
  const practice = asRecord(research.practice);
  if (!types.length && !platforms.length && !practice.name) return null;
  return (
    <Section title="Partner fit">
      {types.length ? (
        <div className="mb-2 flex flex-wrap gap-1.5" data-tour="partner-research-types">
          {types.map((type) => (
            <Tag key={type} color="purple">
              {type}
            </Tag>
          ))}
        </div>
      ) : null}
      {platforms.length ? (
        <table className="mb-2 w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-fg-muted">
              <th className="font-medium">Platform</th>
              <th className="font-medium">Partner tier</th>
              <th className="font-medium">Certified people</th>
              <th className="font-medium">Source</th>
            </tr>
          </thead>
          <tbody>
            {platforms.map((item) => (
              <tr key={String(item.platform)}>
                <td>{String(item.platform)}</td>
                <td>{item.partner_tier ? String(item.partner_tier) : "—"}</td>
                <td className="tabular-nums">{item.certified_people != null ? String(item.certified_people) : "—"}</td>
                <td>
                  <Source url={item.source_url} label="Link" />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      {practice.name ? (
        <dl className="grid gap-x-4 gap-y-2 sm:grid-cols-3">
          <Fact label="Practice">{String(practice.name)}</Fact>
          <Fact label="Consultants">{practice.consultants != null ? String(practice.consultants) : null}</Fact>
          <Fact label="Evidence">{practice.evidence ? <Source url={practice.source_url} label={practice.evidence} /> : null}</Fact>
        </dl>
      ) : null}
    </Section>
  );
}
