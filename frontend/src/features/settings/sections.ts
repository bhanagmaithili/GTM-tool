import type { LucideIcon } from "lucide-react";
import { Activity, AlertTriangle, BadgeCheck, BarChart2, BellRing, BookOpen, Bot, BrainCircuit, Cable, CalendarDays, CircleHelp, Clock, Database, GraduationCap, Inbox, Layers, Library, ListChecks, MessageSquare, MessagesSquare, PenLine, PencilLine, PhoneCall, Plug, Radar, Repeat, Route, ScrollText, Send, ShieldCheck, Target, Trash2, Users } from "lucide-react";

export type SectionKey =
  | "email"
  | "inboxes"
  | "zippy"
  | "general"
  | "team"
  | "permissions"
  | "feedback"
  | "pipeline"
  | "fields"
  | "plan"
  | "alerts"
  | "notifications"
  | "outreach"
  | "prompts"
  | "sales-library"
  | "beacon-facts"
  | "faqs"
  | "writing-styles"
  | "routing"
  | "calling"
  | "agents"
  | "events"
  | "marketing"
  | "sequences"
  | "knowledge"
  | "reports"
  | "integrations"
  | "ai"
  | "adoption"
  | "health"
  | "trash"
  | "audit"
  | "contact_edits"
  | "migration"
  | "training"
  | "danger";

/**
 * everyone: your own settings. team: shared, and anyone on the team changes them.
 * read: everyone sees them, admins (or a role with the power) change them. admin: admins only.
 */
export type Access = "everyone" | "team" | "read" | "admin";

export interface SectionInfo {
  key: SectionKey;
  label: string;
  group: (typeof GROUPS)[number];
  icon: LucideIcon;
  /** What it's for, in one line: the page subtitle and the search result. */
  summary: string;
  /** Words people search for that the label doesn't say. */
  keywords: string;
  access: Access;
  /** read: the permission that lets someone besides admins change it. admin: the one that lets someone else open it. */
  capability?: string;
}

export const SECTIONS: SectionInfo[] = [
  {
    key: "email",
    label: "Connections",
    group: "Your account",
    icon: Cable,
    summary: "Gmail, calendar, sending, your phone and Watchtower: what's working, and the one thing to fix.",
    keywords: "gmail inbox email mailbox calendar send personal sync connect reconnect push phone mobile call dialer device notifications chrome extension linkedin watchtower download install update sales navigator",
    access: "everyone",
  },
  {
    key: "inboxes",
    label: "My outreach inboxes",
    group: "Your account",
    icon: Inbox,
    summary: "The inboxes your campaign email goes from: connect them, see what each can send today, and write your signature.",
    keywords: "outreach inbox inboxes mailbox gmail connect warm up warmup ramp cap bounce paused signature campaign sending domain learned edits style rules writing",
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
    group: "Data & delivery",
    icon: Clock,
    summary: "The workspace time zone every dashboard, scorecard and report counts days, weeks and months in.",
    keywords: "time zone timezone clock day week month start general workspace",
    access: "read",
  },
  {
    key: "team",
    label: "Team",
    group: "Team & access",
    icon: Users,
    summary: "Who's on the team, their roles, who counts in Sales Analytics, and whose mailbox is connected.",
    keywords: "members users people roles add invite deactivate delete roster pods mailbox gmail connected sync never log exclude",
    access: "read",
    capability: "manage_users",
  },
  {
    key: "permissions",
    label: "Roles & permissions",
    group: "Team & access",
    icon: ShieldCheck,
    summary: "What each role can do on top of the open team rules.",
    keywords: "roles permissions import migrate manage team reports pre-meeting visibility access",
    access: "read",
  },
  {
    key: "pipeline",
    label: "Pipeline",
    group: "Sales process",
    icon: Layers,
    summary: "Deal stages, what each one asks for, its time limit, its win odds and funnel step.",
    keywords: "stages lanes deal funnel tofu mofu bofu stall probability win odds forecast rules meddpicc close reason use case",
    access: "read",
  },
  {
    key: "fields",
    label: "Fields & options",
    group: "Sales process",
    icon: ListChecks,
    summary: "The options every dropdown offers: statuses, sources, dispositions, templates.",
    keywords: "picklist options dropdown statuses sources dispositions personas close reasons templates labels colours",
    access: "read",
  },
  {
    key: "plan",
    label: "Sales plan",
    group: "Sales process",
    icon: Target,
    summary: "Every target: SDR points and quota, AE quota and ramp, the gates, the weekly and monthly scorecard targets and colours, and who the plan covers.",
    keywords: "comp plan compensation quota points m1 m2 m4 motion attainment ramp gate activity pipeline coverage acv fiscal year incentive targets analytics weekly monthly scorecard colours rag green amber red calls emails demos pocs",
    access: "read",
    capability: "manage_plan",
  },
  {
    key: "alerts",
    label: "Alerts",
    group: "Sales process",
    icon: BellRing,
    summary: "Which alerts the CRM sends, who hears, and who it goes to next: unmarked first meetings, deals over their stage limit, thin pipeline, pace.",
    keywords: "alerts rules reminders escalation notify notifications inbox stalled deal review first meeting qualify pace pipeline coverage milestone pip",
    access: "read",
    capability: "manage_alerts",
  },
  {
    key: "notifications",
    label: "Notifications",
    group: "Sales process",
    icon: MessageSquare,
    summary: "What the CRM posts to Google Chat and emails: the chat spaces, the rules, and a log of every send.",
    keywords: "notifications chat google webhook space email rules digest demos high intent fallback sender pause",
    access: "admin",
    capability: "manage_alerts",
  },
  {
    key: "agents",
    label: "Agents & Workflows",
    group: "Sales process",
    icon: Radar,
    summary: "The Agent Studio webhooks and agents the CRM calls, when account research runs, how long accounts stay excluded, and every run.",
    keywords: "studio agent workflow slot sourcing research schedule target motion exclusion window test run log linkedin watch list competitor influencer watchtower",
    access: "admin",
    capability: "manage_sourcing",
  },
  {
    key: "events",
    label: "Events",
    group: "Sales process",
    icon: CalendarDays,
    summary: "The events we watch, who's going, and which accounts are sponsoring, exhibiting or speaking.",
    keywords: "event conference sponsor exhibitor speaker participation tsia pavilion attending sweep",
    access: "read",
    capability: "manage_sourcing",
  },
  { key: "marketing", label: "Marketing", group: "Sales process", icon: Radar, summary: "The community watch list: where the community scout looks, the topics, and who answers there.", keywords: "marketing community watch list scout reddit subreddit forum slack linkedin group answerer answered cards topics keywords", access: "admin", capability: "marketing_workspace" },
  { key: "routing", label: "Lead routing", group: "Sales process", icon: Route, summary: "Who approves inbound leads, who gets each one, and how fast they must reach out.", keywords: "round robin assignment assign approve approver annie sdr rotation territory us pickup sla working hours inbound leads", access: "read", capability: "manage_routing" },
  { key: "calling", label: "Calling", group: "Sales process", icon: PhoneCall, summary: "Which tool the Call button uses for each country, the Aircall connection, and each rep's Aircall user and number.", keywords: "call calling aircall phone dial dialer dialler country rules tool number rep mapping", access: "admin" },
  {
    key: "outreach",
    label: "Outreach",
    group: "Sales process",
    icon: Send,
    summary: "Campaigns' own rules: outreach domains, the default template, the P.S. line, the send window, and how hard each inbox works.",
    keywords: "outreach campaign domains template ps line send window inbox cap ramp bounce enrollment limit",
    access: "read",
    capability: "manage_sequences",
  },
  {
    key: "sequences",
    label: "Sequences",
    group: "Sales process",
    icon: Repeat,
    summary: "When sequences send and how fast: sending hours and days, the daily cap per mailbox, holidays, and each mailbox's bounces.",
    keywords: "sequence cadence outreach sending window hours days cap limit throttle gap holidays bounce mailbox deliverability reply company stop",
    access: "read",
    capability: "manage_sequences",
  },
  {
    key: "prompts",
    label: "Prompts",
    group: "AI & knowledge",
    icon: PenLine,
    summary: "How the team's emails and LinkedIn notes get written: the instructions and sample messages behind each kind of draft.",
    keywords: "prompt prompts templates tone voice writing style drafts email linkedin connection note message samples examples personal robotic signal",
    access: "read",
    capability: "manage_sequences",
  },
  { key: "sales-library", label: "Sales Library", group: "AI & knowledge", icon: Library, summary: "The library agents attach from: the master sheet, Sync now, broken links and proof points.", keywords: "sales library collateral sheet sync links proof points roi template videos attachments", access: "read", capability: "review_sales_sourcing" },
  { key: "beacon-facts", label: "Beacon facts", group: "AI & knowledge", icon: BadgeCheck, summary: "The claims agents may state as fact, with versions, and the exchange rates ROI models use.", keywords: "beacon facts claims security compliance deployment clients proof fx exchange rate gbp usd", access: "read", capability: "review_sales_sourcing" },
  { key: "faqs", label: "FAQs", group: "AI & knowledge", icon: CircleHelp, summary: "Approved answers to questions clients ask, which agents use when writing, and questions the CRM suggests adding.", keywords: "faq faqs questions answers objections client suggestions approved agents writing replies", access: "admin", capability: "review_sales_sourcing" },
  { key: "writing-styles", label: "Writing styles", group: "AI & knowledge", icon: PenLine, summary: "What the CRM learned about each rep's writing, which they approve or turn off themselves. You can see it and reset it.", keywords: "writing style rules learned edits habits reps greeting sign-off length reset per rep", access: "admin" },
  {
    key: "knowledge",
    label: "Team knowledge",
    group: "AI & knowledge",
    icon: BookOpen,
    summary: "The team's documents Zippy works from: the sales SOP, training, the comp plan, battlecards and call scripts.",
    keywords: "zippy knowledge documents sop playbook training manual bdr comp plan battlecards objections scripts personas google doc pdf brief context",
    access: "read",
    capability: "manage_knowledge",
  },
  {
    key: "reports",
    label: "Reports",
    group: "Data & delivery",
    icon: Send,
    summary: "Pod call reports, the weekly digest, the team activity report and stage alerts.",
    keywords: "reports email schedule recipients digest pod call team activity alerts preview send",
    access: "read",
    capability: "manage_reports",
  },
  {
    key: "integrations",
    label: "Integrations & sync",
    group: "Data & delivery",
    icon: Plug,
    summary: "The report sender, lead senders, tl;dv and how often things sync.",
    keywords: "gmail report sender tldv sync schedule interval calendar zippy keys",
    access: "read",
  },
  {
    key: "ai",
    label: "AI usage",
    group: "AI & knowledge",
    icon: BrainCircuit,
    summary: "What AI costs and who uses it; Zippy's monthly limit and what it knows about Beacon.",
    keywords: "ai usage cost spend tokens claude zippy budget limit audit model company context prompt",
    access: "admin",
  },
  {
    key: "adoption",
    label: "Feature use",
    group: "Admin tools",
    icon: BarChart2,
    summary: "Which parts of the CRM each role uses, and which nobody opens.",
    keywords: "adoption usage features pages analytics engagement who uses logins activity",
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
  { key: "trash", label: "Trash", group: "Admin tools", icon: Trash2, summary: "Restore deleted accounts and deals; see who deleted a prospect.", keywords: "deleted restore trash undo prospect who deleted", access: "admin" },
  {
    key: "feedback",
    label: "Feedback",
    group: "Team & access",
    icon: MessagesSquare,
    summary: "Who can see the Feedback board, who reviews it and who approves work for development.",
    keywords: "feedback board reviewers approvers roadmap",
    access: "admin",
  },
  {
    key: "audit",
    label: "Access log",
    group: "Team & access",
    icon: ScrollText,
    summary: "Who viewed as whom, changed a permission or a teammate, exported, deleted in bulk or wiped.",
    keywords: "audit log access history view as impersonate export wipe security permissions",
    access: "admin",
    capability: "view_audit_log",
  },
  { key: "contact_edits", label: "Contact edits", group: "Team & access", icon: PencilLine, summary: "Every change reps made to prospects' phone numbers, emails and LinkedIn: who, when, from what to what.", keywords: "contact edits phone email linkedin changed corrected review prospect details", access: "admin" },
  { key: "training", label: "Training", group: "Admin tools", icon: GraduationCap, summary: "Who's completed which simulation, by person and release, and where people stumble.", keywords: "training simulations walkthrough onboarding completion release whats new", access: "admin" },
  { key: "migration", label: "Migration", group: "Admin tools", icon: Database, summary: "The move to the new dashboard: each job from M0 to M10, what it did, and undoing a batch.", keywords: "migration import go live rep sheets dedupe merge instantly history suppression prospecting eligibility snapshot undo batch studio credits", access: "admin" },
  { key: "danger", label: "Danger zone", group: "Admin tools", icon: AlertTriangle, summary: "Permanent, team-wide data wipes.", keywords: "reset wipe clear delete all", access: "admin" },
];

// Personal first, then the workspace by job, then the admin tools.
export const GROUPS = ["Your account", "Sales process", "Team & access", "AI & knowledge", "Data & delivery", "Admin tools"] as const;

/** Sections whose name, summary or keywords match every word of the query. */
export function searchSections(sections: SectionInfo[], query: string): SectionInfo[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return sections;
  return sections.filter((section) => {
    const text = `${section.label} ${section.summary} ${section.keywords}`.toLowerCase();
    return words.every((word) => text.includes(word));
  });
}
