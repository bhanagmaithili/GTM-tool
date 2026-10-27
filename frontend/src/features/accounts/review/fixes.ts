import { getAccount } from "@/shared/api/generated/accounts/accounts";
import { listProspects } from "@/shared/api/generated/prospects/prospects";
import { assignAccount, assignProspect } from "@/shared/api/legacy";
import { moveProspect, updateDomains, type DomainCorrection, type Misattached, type SdrConflict } from "@/shared/api/legacyAccounts";
import type { AliasGap } from "./review";

/** One way to resolve a row: what it does (said before it runs) and the change itself. */
export interface Fix {
  label: string;
  explain: string;
  run: () => Promise<string>;
  /** What the report drops once it's done. */
  resolves: { sdr?: string; prospects?: string[]; domains?: string[] };
}

export function sdrFixes(row: SdrConflict): Fix[] {
  const accountSdr = row.company_sdr_name ?? "the account's SDR";
  const prospectSdr = row.contact_sdr_name ?? "the prospects' SDR";
  const resolves = { sdr: `${row.company_id}:${row.contact_sdr_id}` };
  return [
    {
      label: `Account to ${prospectSdr}`,
      explain: `${row.company_name}'s SDR becomes ${prospectSdr}, who already works its prospects.`,
      run: async () => {
        await assignAccount(row.company_id, "sdr", row.contact_sdr_id);
        return `${row.company_name} now belongs to ${prospectSdr}`;
      },
      resolves,
    },
    {
      label: `${row.prospect_count} prospect${row.prospect_count === 1 ? "" : "s"} to ${accountSdr}`,
      explain: `${row.prospect_count} prospect${row.prospect_count === 1 ? "" : "s"} at ${row.company_name} move from ${prospectSdr} to ${accountSdr}. An SDR hand-off resets their outreach progress.`,
      run: async () => {
        const page = await listProspects({ account_id: row.company_id, sdr: [row.contact_sdr_id], limit: 200 });
        for (const prospect of page.items) await assignProspect(prospect.id, "sdr", row.company_sdr_id);
        return `${page.items.length} prospect${page.items.length === 1 ? "" : "s"} moved to ${accountSdr}`;
      },
      resolves,
    },
  ];
}

async function addAlias(accountId: string, domain: string) {
  // The classic save replaces the whole alias list, so read the current one first.
  const account = await getAccount(accountId);
  if (!account.additional_domains.includes(domain)) await updateDomains(accountId, { additional_domains: [...account.additional_domains, domain] });
}

export function gapFix(gap: AliasGap): Fix {
  return {
    label: `Add ${gap.domain}`,
    explain: `${gap.domain} becomes another domain of ${gap.accountName}, so its ${gap.prospects.length} prospect${gap.prospects.length === 1 ? "" : "s"} (and future ones) match it.`,
    run: async () => {
      await addAlias(gap.accountId, gap.domain);
      return `${gap.domain} added to ${gap.accountName}`;
    },
    resolves: { prospects: gap.prospects.map((prospect) => prospect.contact_id) },
  };
}

export function moveFix(row: Misattached): Fix | null {
  const targetId = row.suggested_company_id ?? row.domain_owner_id;
  const targetName = row.suggested_company_name ?? row.domain_owner_name ?? "the account that owns the domain";
  if (!targetId) return null;
  return {
    label: `Move to ${targetName}`,
    explain: `${row.contact_name || row.contact_email} moves from ${row.current_company_name ?? "their account"} to ${targetName}, which owns ${row.contact_domain}.`,
    run: async () => {
      await moveProspect(row.contact_id, targetId);
      return `${row.contact_name || "Prospect"} moved to ${targetName}`;
    },
    resolves: { prospects: [row.contact_id] },
  };
}

export function domainFixes(row: DomainCorrection): Fix[] {
  const resolves = { domains: [row.company_id] };
  const alias: Fix = {
    label: "Add as another domain",
    explain: `${row.company_name} keeps ${row.current_domain} and also matches ${row.suggested_domain}.`,
    run: async () => {
      await addAlias(row.company_id, row.suggested_domain);
      return `${row.suggested_domain} added to ${row.company_name}`;
    },
    resolves,
  };
  if (row.suggested_domain_taken) return [alias];
  return [
    {
      label: `Use ${row.suggested_domain}`,
      explain: `${row.company_name}'s website becomes ${row.suggested_domain}, the domain ${row.evidence_count} of its prospects' emails use.`,
      run: async () => {
        await updateDomains(row.company_id, { domain: row.suggested_domain });
        return `${row.company_name} now uses ${row.suggested_domain}`;
      },
      resolves,
    },
    alias,
  ];
}
