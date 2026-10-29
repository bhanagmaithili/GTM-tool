import { ExternalLink, LogOut } from "lucide-react";

import { Avatar, Button, Menu, MenuContent, MenuItem, MenuTrigger } from "@/shared/ui";
import { CRM_URL } from "../config";
import type { PageContext } from "../messages";
import type { Session } from "../session";
import { CompanyView } from "./CompanyView";
import { Connect } from "./Connect";
import { PersonView } from "./PersonView";
import { Search } from "./Search";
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

function PageView({ context }: { context: PageContext | null }) {
  if (!context) return null;
  if (context.kind === "profile") return <PersonView key={context.url} context={context} />;
  if (context.kind === "company" || context.kind === "job") return <CompanyView key={`${context.url}|${context.company ?? ""}`} context={context} />;
  if (isCompanySite(context)) return <CompanyView key={new URL(context.url).hostname} context={context} quiet />;
  return null;
}

function Header({ session, onSignOut }: { session: Session | null; onSignOut: () => void }) {
  return (
    <header className="flex items-center justify-between gap-2 border-b border-line px-3 py-2">
      <a href={CRM_URL} target="_blank" rel="noreferrer" className="flex items-center gap-2 text-sm font-semibold text-fg">
        <img src="/icons/icon-32.png" alt="" className="size-5 rounded" />
        Beacon CRM
      </a>
      {session ? (
        <Menu>
          <MenuTrigger asChild>
            <Button size="icon" variant="ghost" aria-label={`Signed in as ${session.user.name}`}>
              <Avatar name={session.user.name} />
            </Button>
          </MenuTrigger>
          <MenuContent align="end">
            <MenuItem onSelect={() => void chrome.tabs.create({ url: CRM_URL })}>
              <ExternalLink /> Open the CRM
            </MenuItem>
            <MenuItem onSelect={onSignOut}>
              <LogOut /> Sign out of the extension
            </MenuItem>
          </MenuContent>
        </Menu>
      ) : null}
    </header>
  );
}

/** The side panel: what the current page is in the CRM, and search for everything else. */
export function App({ initial }: { initial: Session | null }) {
  const { session, signOut } = useSession(initial);
  const page = usePage();
  return (
    <div className="flex min-h-screen flex-col bg-surface-raised">
      <Header session={session} onSignOut={signOut} />
      <main className="flex flex-col gap-3 p-3">
        {session ? (
          <>
            <PageView context={page.context} />
            <Search />
          </>
        ) : (
          <Connect />
        )}
      </main>
    </div>
  );
}
