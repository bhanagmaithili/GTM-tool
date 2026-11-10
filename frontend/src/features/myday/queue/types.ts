import type {
  AlertView,
  Callable,
  CloseDate,
  DeliveryItem,
  EngagementBrief,
  FitAccountView,
  FirstMeeting,
  FollowUp,
  InboxItem,
  Meeting,
  MyMeddpicc,
  MyMoveAsk,
  NoCampaign,
  MyMissingNotes,
  NewLead,
  Reply,
  ReviewItem,
  Suggestion,
  TaskItem,
} from "@/shared/api/generated/model";

export type QueueVerb = "approve" | "decide" | "do";
export type Bucket = 1 | 2 | 3 | 4 | 5;

/** A deal that needs a move, from either list that names it (My day's reasons, the deal cycle's engagement tag). */
export interface DealRow {
  id: string;
  name: string;
  value: number | null;
  stage: string | null;
  daysInStage: number | null;
  reasons: string[];
  nextStep: string | null;
  nextStepDueAt: string | null;
  engagement: EngagementBrief | null;
  nextAction: string | null;
}

/** The same call asked two ways: the deal cycle's decision, and the plan's record of a first meeting. */
export interface QualifyRow {
  dealId: string | null;
  dealName: string;
  dueAt: string | null;
  overdue: boolean;
  /** The deal cycle is waiting on this deal's answer. */
  decision: boolean;
  firstMeeting: FirstMeeting | null;
}

export interface ResearchRow {
  total: number;
  motions: { motion: string; pending: number }[];
  resubmitted: number;
}

/** Something a reviewer keeps tidy for the team: where it is and what it says. */
export interface ToFix {
  key: string;
  title: string;
  subtitle?: string;
  to: string;
  action: string;
  /** How many things it stands for, when it is a list ("23 accounts with no campaign"). One when left out. */
  count?: number;
}

interface Sources {
  needs_you: DeliveryItem;
  fit_account: FitAccountView;
  no_campaign: NoCampaign;
  deal_drafts: { count: number };
  campaign_steps: { count: number };
  pricing: InboxItem;
  research: ResearchRow;
  partner_research: { count: number };
  backlog: { unassigned: number; thin: number };
  agency: { count: number; withComments: number };
  older: { count: number };
  pauses_review: { count: number };
  prospects_review: { count: number; mine: boolean };
  to_fix: ToFix;
  missing_notes: MyMissingNotes;
  log_outcome: Meeting;
  link_account: Meeting;
  qualify: QualifyRow;
  reply: Reply;
  suggestion: Suggestion;
  intent: AlertView;
  escalation: { item: InboxItem | null; review: ReviewItem | null };
  update_asked: InboxItem;
  callback: FollowUp;
  step: TaskItem;
  commitment: TaskItem;
  task: TaskItem;
  new_lead: NewLead;
  deal_move: DealRow;
  cooling: DealRow;
  close_date: CloseDate;
  meddpicc: MyMeddpicc;
  move_ask: MyMoveAsk;
  inbox: InboxItem;
}

export type QueueKind = keyof Sources;
export type AgentName = "drafter" | "reply" | "deal_assistant" | "intent" | "sourcing";

interface ItemBase {
  /** `${kind}:${sourceId}` */
  id: string;
  verb: QueueVerb;
  bucket: Bucket;
  dueAt: Date | null;
  overdue: boolean;
  agent?: AgentName;
  groupKey?: string;
  /** Feeds the dialler. */
  callable?: Callable;
  value?: number;
  dealId?: string;
  meetingId?: string;
}

export type QueueItem = { [Kind in QueueKind]: ItemBase & { kind: Kind; source: Sources[Kind] } }[QueueKind];
export type ItemOf<Kind extends QueueKind> = Extract<QueueItem, { kind: Kind }>;

/** What the reviewer's Approve rows count; each piece only when the person holds that review. */
export interface ReviewerCounts {
  research?: ResearchRow;
  partner?: number;
  backlog?: { unassigned: number; thin: number };
  agency?: number;
  /** How many of those have a comment waiting. */
  agencyComments?: number;
  older?: number;
  /** Reps' pauses waiting for review: admins and the Head of Sales (4 Nov 2026). */
  pauses?: number;
  toFix?: ToFix[];
}
