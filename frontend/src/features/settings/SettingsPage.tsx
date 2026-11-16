import { Settings as SettingsIcon } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ComponentType } from "react";
import { Navigate, NavLink, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { cn } from "@/shared/lib/cn";
import { useMe } from "@/shared/session/me";
import { ErrorState, IconMark, Page, PageHeader, SearchInput, Select, Skeleton, toast } from "@/shared/ui";
import { DangerZoneSection } from "./admin/DangerZoneSection";
import { MigrationSection } from "./admin/MigrationSection";
import { TrainingSection } from "./admin/TrainingSection";
import { HealthSection } from "./admin/HealthSection";
import { AccessLogSection } from "./admin/AccessLogSection";
import { ContactEditsSection } from "./admin/ContactEditsSection";
import { AiUsageSection } from "./admin/AiUsageSection";
import { FeatureUseSection } from "./admin/FeatureUseSection";
import { TrashSection } from "./admin/TrashSection";
import { FieldsSection } from "./fields/FieldsSection";
import { IntegrationsSection } from "./integrations/IntegrationsSection";
import { KnowledgeSection } from "./knowledge/KnowledgeSection";
import { oauthReturn } from "./oauthReturn";
import { ConnectionsSection } from "./personal/ConnectionsSection";
import { InboxesSection } from "./personal/InboxesSection";
import { ZippySection } from "./personal/ZippySection";
import { PipelineSection } from "./pipeline/PipelineSection";
import { ReportsSection } from "./reports/ReportsSection";
import type { SectionProps } from "./sectionProps";
import { GROUPS, SECTIONS, searchSections, type SectionInfo, type SectionKey } from "./sections";
import { canOpenSection } from "./settingsAccess";
import { searchSettings, settingsUrl } from "./settingsSearch";
import { useDataSettings } from "./useDataSettings";
import { useFindSetting } from "./useFindSetting";
import { TeamSection } from "./team/TeamSection";
import { GeneralSection } from "./workspace/GeneralSection";
import { PermissionsSection } from "./workspace/PermissionsSection";
import { SequencesSection } from "./workspace/SequencesSection";
import { AgentsSection } from "./workspace/agents/AgentsSection";
import { EventsSection } from "./workspace/events/EventsSection";
import { MarketingSection } from "./workspace/marketing/MarketingSection";
import { NotificationsSection } from "./workspace/notifications/NotificationsSection";
import { FeedbackAccessSection } from "./workspace/FeedbackAccessSection";
import { OutreachSection } from "./workspace/outreach/OutreachSection";
import { FaqsSection } from "./workspace/faqs/FaqsSection";
import { WritingStylesSection } from "./workspace/styles/WritingStylesSection";
import { BeaconFactsSection } from "./workspace/library/BeaconFactsSection";
import { SalesLibrarySection } from "./workspace/library/SalesLibrarySection";
import { PromptsSection } from "./workspace/prompts/PromptsSection";
import { AlertRulesSection } from "./workspace/alerts/AlertRulesSection";
import { SalesPlanSection } from "./workspace/plan/SalesPlanSection";
import { LeadRoutingSection } from "./workspace/routing/LeadRoutingSection";
import { CallingSection } from "./workspace/calling/CallingSection";

const PAGES: Record<SectionKey, ComponentType<SectionProps>> = {
  email: ConnectionsSection,
  inboxes: InboxesSection,
  zippy: ZippySection,
  general: GeneralSection,
  team: TeamSection,
  permissions: PermissionsSection,
  pipeline: PipelineSection,
  fields: FieldsSection,
  plan: SalesPlanSection,
  alerts: AlertRulesSection,
  agents: AgentsSection,
  events: EventsSection,
  marketing: MarketingSection,
  notifications: NotificationsSection,
  feedback: FeedbackAccessSection,
  outreach: OutreachSection,
  calling: CallingSection,
  prompts: PromptsSection,
  "sales-library": SalesLibrarySection,
  "beacon-facts": BeaconFactsSection,
  faqs: FaqsSection,
  "writing-styles": WritingStylesSection,
  routing: LeadRoutingSection,
  sequences: SequencesSection,
  knowledge: KnowledgeSection,
  reports: ReportsSection,
  integrations: IntegrationsSection,
  ai: AiUsageSection,
  adoption: FeatureUseSection,
  health: HealthSection,
  trash: TrashSection,
  audit: AccessLogSection,
  contact_edits: ContactEditsSection,
  migration: MigrationSection,
  training: TrainingSection,
  danger: DangerZoneSection,
};

// Sections that moved: old links and bookmarks land where the settings went.
const MOVED: Record<string, SectionKey> = { targets: "plan" };

/** Who may change what: your own settings always; workspace ones as admin, or with the permission a section names. */
function editableBy(section: SectionInfo, isAdmin: boolean, capabilities: string[]): boolean {
  if (section.access === "everyone" || section.access === "team") return true;
  return isAdmin || Boolean(section.capability && capabilities.includes(section.capability));
}

/** All settings in one place: yours, the workspace's, and the admin tools, findable by search. */
export function SettingsPage() {
  const { section: raw = "email" } = useParams();
  const navigate = useNavigate();
  const { data: me, isLoading, error } = useMe();
  const [query, setQuery] = useState("");
  const [params] = useSearchParams();
  const handled = useRef(false);
  useFindSetting();
  const open = useMemo(() => (me ? SECTIONS.filter((section) => canOpenSection(section, me.is_admin && !me.view_only, me.capabilities)) : []), [me]);
  const dataSettings = useDataSettings(open, query.trim().length > 0);

  // Back from connecting a Google account: say how it went and open the section it belongs to.
  useEffect(() => {
    if (handled.current || !me) return;
    const back = oauthReturn(params);
    if (!back) return;
    handled.current = true;
    if (back.ok) toast.success(back.message);
    else toast.error(back.message);
    navigate(`/settings/${back.section}`, { replace: true });
  }, [me, params, navigate]);

  if (isLoading) return <Skeleton className="m-6 h-96" />;
  if (error || !me) return <ErrorState title="Couldn't load your settings" />;
  // Viewing as someone else, you see what they see and change nothing.
  const isAdmin = me.is_admin && !me.view_only;
  // While viewing as someone, their permissions decide what you see, never what you can change.
  const canChange = me.view_only ? [] : me.capabilities;
  const visible = SECTIONS.filter((section) => canOpenSection(section, isAdmin, me.capabilities));
  if (MOVED[raw]) return <Navigate to={`/settings/${MOVED[raw]}`} replace />;
  const current = visible.find((section) => section.key === raw);
  if (!current) return <Navigate to="/settings/email" replace />;
  const found = searchSections(visible, query);
  const settingHits = query.trim() ? searchSettings(visible, query, 40, dataSettings, isAdmin).filter((hit) => hit.kind !== "section") : [];
  const Section = PAGES[current.key];

  return (
    <Page>
      <PageHeader
        icon={
          <IconMark>
            <SettingsIcon />
          </IconMark>
        }
        title="Settings"
        description={`${current.label}: ${current.summary}`}
      />
      <div className="flex min-w-0 flex-1 flex-col md:flex-row">
        <aside className="shrink-0 border-b border-line px-4 py-3 md:w-60 md:border-r md:border-b-0 md:px-3 md:py-4">
          <div className="md:sticky md:top-4">
            <SearchInput
              value={query}
              onChange={setQuery}
              placeholder="Search settings"
              aria-label="Search settings"
              onKeyDown={(event) => {
                if (event.key === "Enter" && (found[0] || settingHits[0])) {
                  navigate(found[0] ? `/settings/${found[0].key}` : settingsUrl(settingHits[0]));
                  setQuery("");
                }
              }}
            />
            <Select aria-label="Section" value={current.key} onChange={(event) => navigate(`/settings/${event.target.value}`)} className="mt-2 md:hidden">
              {visible.map((section) => (
                <option key={section.key} value={section.key}>
                  {section.label}
                </option>
              ))}
            </Select>
            <nav aria-label="Settings sections" className={cn("mt-3 flex-col gap-4", query ? "flex" : "hidden md:flex")}>
              {GROUPS.map((group) => {
                const items = found.filter((section) => section.group === group);
                if (!items.length) return null;
                return (
                  <div key={group}>
                    <p className="px-2 pb-1 text-xs font-medium text-fg-muted">{group}</p>
                    {items.map((section) => (
                      <NavLink
                        key={section.key}
                        to={`/settings/${section.key}`}
                        onClick={() => setQuery("")}
                        className={({ isActive }) =>
                          cn(
                            "flex items-center gap-2 rounded-md px-2 py-1.5 text-sm transition-colors [&_svg]:size-4",
                            isActive ? "bg-surface-overlay font-medium text-fg" : "text-fg-muted hover:bg-surface-raised hover:text-fg",
                          )
                        }
                      >
                        <section.icon aria-hidden />
                        <span className="min-w-0 flex-1 truncate">{section.label}</span>
                      </NavLink>
                    ))}
                  </div>
                );
              })}
              {settingHits.length ? (
                <div>
                  <p className="px-2 pb-1 text-xs font-medium text-fg-muted">Settings</p>
                  {settingHits.slice(0, 12).map((hit) => (
                    <NavLink
                      key={hit.key}
                      to={settingsUrl(hit)}
                      onClick={() => setQuery("")}
                      className="flex flex-col rounded-md px-2 py-1.5 text-sm text-fg-muted transition-colors hover:bg-surface-raised hover:text-fg"
                    >
                      <span className="truncate text-fg">{hit.title}</span>
                      <span className="truncate text-xs">{[hit.section.label, hit.card].filter(Boolean).join(" › ")}</span>
                    </NavLink>
                  ))}
                </div>
              ) : null}
              {!found.length && !settingHits.length ? <p className="px-2 text-sm text-fg-muted">Nothing matches. Try another word.</p> : null}
            </nav>
          </div>
        </aside>
        <div className="min-w-0 flex-1 px-4 py-5 md:px-6">
          <Section me={me} canEdit={editableBy(current, isAdmin, canChange)} />
        </div>
      </div>
    </Page>
  );
}

export default SettingsPage;
