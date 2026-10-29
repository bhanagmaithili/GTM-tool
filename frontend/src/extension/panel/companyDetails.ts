/**
 * A company's details from its LinkedIn page, as the CRM's account fields, and the writes that save them. Values
 * saved from LinkedIn are marked so (source "linkedin"), and the CRM's research leaves them alone.
 */
import { getAccount, updateAccount } from "@/shared/api/generated/accounts/accounts";
import type { AccountListItem, AccountPatch } from "@/shared/api/generated/model";
import { addAccount, updateDomains } from "@/shared/api/legacyAccounts";
import type { PageContext } from "../messages";

export interface CompanyDetails {
  name: string;
  domain?: string;
  industry?: string;
  employeeCount?: number;
  headquarters?: string;
  description?: string;
}

/** "10,001+ employees" is 10001 and "51-200 employees" is 51: the first number, as the CRM's imports read sizes. */
export function employeeCount(size: string | undefined): number | undefined {
  const match = /(\d[\d,]*(?:\.\d+)?)\s*([km])?/i.exec(size ?? "");
  if (!match) return undefined;
  const unit = match[2]?.toLowerCase();
  const value = Math.round(parseFloat(match[1].replace(/,/g, "")) * (unit === "k" ? 1000 : unit === "m" ? 1_000_000 : 1));
  return Number.isFinite(value) && value > 0 ? value : undefined;
}

/** "https://www.acme.com/about" is "acme.com". */
export function domainOf(url: string | undefined): string | undefined {
  const text = (url ?? "").trim();
  if (!text) return undefined;
  try {
    return new URL(/^https?:\/\//i.test(text) ? text : `https://${text}`).hostname.replace(/^www\./, "") || undefined;
  } catch {
    return undefined;
  }
}

const FREE_MAIL = new Set(["gmail.com", "googlemail.com", "yahoo.com", "outlook.com", "hotmail.com", "live.com", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com"]);

/** A work email's domain, which is the company's website; free mail says nothing about the company. */
export function domainFromEmail(email: string): string | undefined {
  const domain = email.trim().toLowerCase().split("@")[1];
  return domain && domain.includes(".") && !FREE_MAIL.has(domain) ? domain : undefined;
}

export function detailsFromPage(context: PageContext): CompanyDetails {
  return {
    name: context.company ?? "",
    domain: domainOf(context.website),
    industry: context.industry,
    employeeCount: employeeCount(context.size),
    headquarters: context.headquarters,
    description: context.about,
  };
}

const patchOf = (details: Partial<CompanyDetails>): Omit<AccountPatch, "version"> => ({
  ...(details.industry ? { industry: details.industry } : {}),
  ...(details.employeeCount ? { employee_count: details.employeeCount } : {}),
  ...(details.headquarters ? { headquarters: details.headquarters } : {}),
  ...(details.description ? { description: details.description } : {}),
});

async function saveFromLinkedIn(accountId: string, details: Partial<CompanyDetails>) {
  const patch = patchOf(details);
  if (!Object.keys(patch).length) return;
  const { version } = await getAccount(accountId);
  await updateAccount(accountId, { version, ...patch }, { source: "linkedin" });
}

/** Add the account (the CRM researches it, as any new account), then save what LinkedIn shows about it. */
export async function addAccountWithDetails(details: CompanyDetails): Promise<string> {
  const batch = await addAccount({ name: details.name.trim(), domain: details.domain?.trim() || null });
  const accountId = batch.meta?.company_id;
  if (!accountId) throw new Error("The account was added, but the CRM didn't say which it is. Search for it.");
  await saveFromLinkedIn(accountId, details);
  return accountId;
}

/** The details LinkedIn has that the account doesn't: nothing a person or research already set is replaced. */
export function missingDetails(account: AccountListItem, details: CompanyDetails): { label: string; value: string }[] {
  const missing: { label: string; value: string }[] = [];
  if (account.domain_unresolved && details.domain) missing.push({ label: "Website", value: details.domain });
  if (!account.industry && details.industry) missing.push({ label: "Industry", value: details.industry });
  if (!account.employee_count && details.employeeCount) missing.push({ label: "Employees", value: details.employeeCount.toLocaleString("en-US") });
  if (!account.headquarters && details.headquarters) missing.push({ label: "Headquarters", value: details.headquarters });
  return missing;
}

/** Fill in only the missing details; a placeholder domain is replaced through the classic write, which re-matches prospects. */
export async function fillFromLinkedIn(account: AccountListItem, details: CompanyDetails) {
  if (account.domain_unresolved && details.domain) await updateDomains(account.id, { domain: details.domain });
  await saveFromLinkedIn(account.id, {
    ...(account.industry ? {} : { industry: details.industry }),
    ...(account.employee_count ? {} : { employeeCount: details.employeeCount }),
    ...(account.headquarters ? {} : { headquarters: details.headquarters }),
  });
}
