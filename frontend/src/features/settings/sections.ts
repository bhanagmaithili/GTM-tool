import type { LucideIcon } from "lucide-react";
import { Activity, AlertTriangle, Bell, BellRing, BookOpen, Bot, BrainCircuit, CalendarClock, Clock, Layers, ListChecks, Mail, Plug, Route, ScrollText, Send, ShieldCheck, Sparkles, Target, Trash2, Users } from "lucide-react";

export type SectionKey =
  | "email"
  | "notifications"
  | "zippy"
  | "general"
  | "team"
  | "permissions"
  | "pipeline"
  | "fields"
  | "plan"
  | "alerts"
  | "routing"
  | "outreach"
  | "knowledge"
  | "meetings"
  | "reports"
  | "integrations"
  | "ai"
  | "health"
  | "trash"
  | "audit"
  | "danger";

/**
 * everyone: your own settings. team: shared, and anyone on the team changes them.
 * read: everyone sees them, admins (or a role with the power) change them. admin: admins only.
 */
export type Access = "everyone" | "team" | "read" | "admin";

export interface SectionInfo {
  key: SectionKey;
  label: string;
  group: "Your account" | "Workspace" | "Admin tools";
  icon: LucideIcon;
  /** What it's for, in one line: the page subtitle and the search result. */
  summary: string;
  /** Words people search for that the label doesn't say. */
  keywords: string;
  access: Access;
  /** read: the permission that lets someone besides admins change it. admin: the one that lets someone else open it. */
  capability?: string;
  /** Hidden from the agency, which isn't in-team (its API refuses these too). */
  teamOnly?: boolean;
}

export const SECTIONS: SectionInfo[] = [
  {
    key: "email",
    label: "Email & calendar",
    group: "Your account",
    icon: Mail,
    summary: "Connect your Gmail and calendar so emails and meetings log themselves.",
    keywords: "gmail inbox calendar personal sync connect reconnect",
    access: "everyone",
  },
  {
    key: "notifications",
    label: "Notifications",
    group: "Your account",
    icon: Bell,
    summary: "Ring your phone when you click Call on the desktop.",
    keywords: "push phone mobile call dialer device",
    access: "everyone",
  },
  {
    key: "zippy",
    label: "Zippy & knowledge",
    group: "Your account",
    icon: Bot,
    summary: "What Zippy can read from Google Drive, and the permissions it has.",
    keywords: "drive folder knowledge index assistant ai documents",
    access: "everyone",
  },
  {
    key: "general",
    label: "General",
    group: "Workspace",
    icon: Clock,
    summary: "The workspace time zone every dashboard, scorecard and report counts days, weeks and months in.",
    keywords: "time zone timezone clock day week month start general workspace",
    access: "read",
  },
  {
    key: "team",
    label: "Team",
    group: "Workspace",
    icon: Users,
    summary: "Who's on the team, their roles, who counts in Sales Analytics, and whose mailbox is connected.",
    keywords: "members users people roles add invite deactivate delete roster pods mailbox gmail connected sync never log exclude",
    access: "read",
    capability: "manage_users",
  },
  {
    key: "permissions",
    label: "Roles & permissions",
    group: "Workspace",
    icon: ShieldCheck,
    summary: "What each role can do on top of the open team rules.",
    keywords: "roles permissions import migrate manage team reports pre-meeting visibility access",
    access: "read",
  },
  {
    key: "pipeline",
    label: "Pipeline",
    group: "Workspace",
    icon: Layers,
    summary: "Deal stages, what each one asks for, when a deal stalls, its win odds and funnel step.",
    keywords: "stages lanes deal funnel tofu mofu bofu stall probability win odds forecast rules meddpicc close reason use case",
    access: "read",
  },
  {
    key: "fields",
    label: "Fields & options",
    group: "Workspace",
    icon: ListChecks,
    summary: "The options every dropdown offers: statuses, sources, dispositions, templates.",
    keywords: "picklist options dropdown statuses sources dispositions personas close reasons templates labels colours",
    access: "read",
  },
  {
    key: "plan",
    label: "Sales plan",
    group: "Workspace",
    icon: Target,
    summary: "Every target: SDR points and quota, AE quota and ramp, the gates, the weekly and monthly scorecard targets and colours, and who the plan covers.",
    keywords: "comp plan compensation quota points m1 m2 m4 motion attainment ramp gate activity pipeline coverage acv fiscal year incentive targets analytics weekly monthly scorecard colours rag green amber red calls emails demos pocs",
    access: "read",
    capability: "manage_plan",
    teamOnly: true,
  },
  {
    key: "alerts",
    label: "Alerts",
    group: "Workspace",
    icon: BellRing,
    summary: "Which alerts the CRM sends, who hears, and who it goes to next: unmarked first meetings, stalled deals, thin pipeline, pace.",
    keywords: "alerts rules reminders escalation notify notifications inbox stalled deal review first meeting qualify pace pipeline coverage milestone pip",
    access: "read",
    capability: "manage_alerts",
    teamOnly: true,
  },
  {
    key: "routing",
    label: "Lead routing",
    group: "Workspace",
    icon: Route,
    summary: "Who approves inbound leads, who gets each one, and how fast they must reach out.",
    keywords: "round robin assignment assign approve approver annie sdr rotation territory us pickup sla working hours inbound leads",
    access: "read",
    capability: "manage_routing",
    teamOnly: true,
  },
  {
    key: "outreach",
    label: "Outreach AI",
    group: "Workspace",
    icon: Sparkles,
    summary: "The shared prompts, step templates and timing AI outreach writes from.",
    keywords: "prompt templates sequence steps timing linkedin email cadence",
    access: "team",
    teamOnly: true,
  },
  {
    key: "knowledge",
    label: "Team knowledge",
    group: "Workspace",
    icon: BookOpen,
    summary: "The team's documents Zippy works from: the sales SOP, training, the comp plan, battlecards and call scripts.",
    keywords: "zippy knowledge documents sop playbook training manual bdr comp plan battlecards objections scripts personas google doc pdf brief context",
    access: "read",
    capability: "manage_knowledge",
  },
  {
    key: "meetings",
    label: "Meeting prep",
    group: "Workspace",
    icon: CalendarClock,
    summary: "Automatic pre-meeting briefs: when they're prepared and sent.",
    keywords: "pre-meeting brief research prep automation demo strategy",
    access: "read",
  },
  {
    key: "reports",
    label: "Reports",
    group: "Workspace",
    icon: Send,
    summary: "Pod call reports, the weekly digest, the team activity report and stage alerts.",
    keywords: "reports email schedule recipients digest pod call team activity alerts preview send",
    access: "read",
    capability: "manage_reports",
    teamOnly: true,
  },
  {
    key: "integrations",
    label: "Integrations & sync",
    group: "Workspace",
    icon: Plug,
    summary: "The report sender, lead senders, tl;dv, ClickUp and how often things sync.",
    keywords: "gmail report sender tldv clickup sync schedule interval calendar zippy keys",
    access: "read",
  },
  {
    key: "ai",
    label: "AI usage",
    group: "Admin tools",
    icon: BrainCircuit,
    summary: "What AI costs and who uses it; Zippy's monthly limit and what it knows about Beacon.",
    keywords: "ai usage cost spend tokens claude zippy budget limit audit model company context prompt",
    access: "admin",
  },
  {
    key: "health",
    label: "System health",
    group: "Admin tools",
    icon: Activity,
    summary: "Scheduled jobs: when each last ran and what failed.",
    keywords: "jobs health cron failing stale",
    access: "admin",
  },
  { key: "trash", label: "Trash", group: "Admin tools", icon: Trash2, summary: "Restore deleted accounts and deals.", keywords: "deleted restore trash undo", access: "admin" },
  {
    key: "audit",
    label: "Access log",
    group: "Admin tools",
    icon: ScrollText,
    summary: "Who viewed as whom, changed a permission or a teammate, exported, deleted in bulk or wiped.",
    keywords: "audit log access history view as impersonate export wipe security permissions",
    access: "admin",
    capability: "view_audit_log",
  },
  {
    key: "danger",
    label: "Danger zone",
    group: "Admin tools",
    icon: AlertTriangle,
    summary: "Permanent, team-wide data wipes.",
    keywords: "reset wipe clear delete all",
    access: "admin",
  },
];

export const GROUPS = ["Your account", "Workspace", "Admin tools"] as const;

/** Sections whose name, summary or keywords match every word of the query. */
export function searchSections(sections: SectionInfo[], query: string): SectionInfo[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return sections;
  return sections.filter((section) => {
    const text = `${section.label} ${section.summary} ${section.keywords}`.toLowerCase();
    return words.every((word) => text.includes(word));
  });
}
