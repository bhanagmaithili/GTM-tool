import { Check, ExternalLink } from "lucide-react";
import { useState } from "react";

import { useSearchDraft } from "@/shared/lib/useSearchDraft";
import { Avatar, Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger, SearchInput, Tag } from "@/shared/ui";
import { CRM_URL, ENV_LABEL } from "../config";
import type { PageContext } from "../messages";
import type { Session } from "../session";
import { CompanyView } from "./CompanyView";
import { Connect } from "./Connect";
import { PersonView } from "./PersonView";
import { SearchResults } from "./Search";
import { useBadge } from "./useBadge";
import { usePage } from "./usePage";
import { useSession } from "./useSession";

// Pages that are tools, not companies: no account lookup there, just search.
const TOOLS = /^(mail|calendar|docs|drive|meet|sheets|slides)\.google\.com$|(^|\.)linkedin\.com$|(^|\.)beacon\.li$|^localhost$/;

function isCompanySite(context: PageContext): boolean {
  if (!/^https?:\/\//.test(context.url)) return false;
  try {
    const host = new URL(context.url).hostname.replace(/^www\./, "");
    return !TOOLS.test(host) && !context.url.startsWith(CRM_URL);
  } catch {
    return false;
  }
}

function PageView({ context, tabId }: { context: PageContext | null; tabId: number | null }) {
  if (!context) return null;
  if (context.kind === "profile") return <PersonView key={context.url} context={context} tabId={tabId} />;
  if (context.kind === "company" || context.kind === "job") return <CompanyView key={`${context.url}|${context.company ?? ""}`} context={context} tabId={tabId} />;
  if (isCompanySite(context)) return <CompanyView key={new URL(context.url).hostname} context={context} tabId={tabId} quiet />;
  return <p className="text-sm text-fg-muted">Open a LinkedIn profile, a company page or a company's website, or search the CRM.</p>;
}

/** The CRM's top bar: the wordmark, and the signed-in person's menu. Signing in and out follows the CRM itself. */
function AppBar({ session }: { session: Session | null }) {
  const [badge, toggleBadge] = useBadge();
  return (
    <header className="flex h-12 items-center justify-between gap-2 border-b border-line px-4">
      <a href={CRM_URL} target="_blank" rel="noreferrer" aria-label="Open Beacon CRM" className="flex items-center gap-2">
        <img src="/icons/beacon-wordmark.png" alt="beacon.li" className="h-[18px] w-auto dark:hidden" />
        <img src="/icons/beacon-wordmark-white.png" alt="beacon.li" className="hidden h-[18px] w-auto dark:block" />
      </a>
      <div className="flex items-center gap-2">
        {ENV_LABEL !== "CRM" ? <Tag>{ENV_LABEL}</Tag> : null}
        <Menu>
          <MenuTrigger asChild>
            <button type="button" aria-label="Menu" className="rounded-full focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
              <Avatar name={session?.user.name ?? "Beacon"} size="md" />
            </button>
          </MenuTrigger>
          <MenuContent align="end">
            <MenuLabel>{session ? `Signed in as ${session.user.name}` : "Signed out"}</MenuLabel>
            <MenuItem onSelect={() => void chrome.tabs.create({ url: CRM_URL })}>
              <ExternalLink /> Open the CRM
            </MenuItem>
            <MenuItem onSelect={toggleBadge} aria-checked={badge} role="menuitemcheckbox">
              {badge ? <Check /> : <span aria-hidden className="size-4" />} Show badge on LinkedIn
            </MenuItem>
          </MenuContent>
        </Menu>
      </div>
    </header>
  );
}

/** The extension: the CRM's top bar and search, then what the current page is in the CRM, in the CRM's own cards. */
export function App({ initial }: { initial: Session | null }) {
  const { session } = useSession(initial);
  const page = usePage();
  const [q, setQ] = useState("");
  const [draft, onDraft] = useSearchDraft(q, setQ);
  const searching = q.trim().length >= 2;
  return (
    <div className="flex min-h-full flex-col bg-surface font-ui text-sm text-fg">
      <AppBar session={session} />
      {session ? (
        <>
          <div className="border-b border-line px-4 py-2">
            <SearchInput value={draft} onChange={onDraft} placeholder="Search accounts, prospects, deals…" aria-label="Search the CRM" />
          </div>
          <main className="flex flex-col gap-4 p-4">{searching ? <SearchResults q={q.trim()} /> : <PageView context={page.context} tabId={page.tabId} />}</main>
        </>
      ) : (
        <main className="p-4">
          <Connect />
        </main>
      )}
    </div>
  );
}
