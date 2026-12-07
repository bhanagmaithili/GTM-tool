import { lazy, Suspense, useEffect } from "react";
import {
  BrowserRouter,
  Routes,
  Route,
  Navigate,
  Outlet,
  useLocation,
  useNavigationType,
} from "react-router-dom";
import { AppProviders } from "@/app/providers";
import { BootScreen } from "@/app/BootScreen";
import { RoleShell } from "@/app/shell/RoleShell";
import { ErrorBoundary } from "@/app/ErrorBoundary";
import ProtectedRoute from "@/app/ProtectedRoute";
import { HomeRedirect, PartnerPage, SalesPage, SharedHubPage, WorkspacePage } from "@/app/workspaceRoutes";
import {
  AccountRedirect,
  AccountsRedirect,
  EventRedirect,
  MeetingsRedirect,
  PipelineRedirect,
  ProspectRedirect,
  ProspectsRedirect,
} from "@/app/redirects";
import { ContentPiecesRedirect, PublishRedirect } from "@/features/marketing/pieces/redirects";
import { AuthProvider } from "@/shared/session/auth";

const Login = lazy(() => import("@/features/auth/LoginPage"));
const AuthCallback = lazy(() => import("@/features/auth/AuthCallbackPage"));
const DataRoomPage = lazy(() => import("@/features/dataroom/DataRoomPage"));
const PricingPage = lazy(() => import("@/features/pricing/PricingPage"));
const EventsPage = lazy(() => import("@/features/events/EventsPage"));
const EventDetailPage = lazy(() => import("@/features/events/EventDetailPage"));
const Dial = lazy(() => import("@/features/dial/DialPage"));
// Rebuilt modules (src/features), loaded on demand.
const ApprovalsPage = lazy(() => import("@/features/events/ApprovalsPage"));
const EventSpendPage = lazy(() => import("@/features/events/EventSpendPage"));
const ApprovalRequestPage = lazy(() => import("@/features/events/ApprovalRequestPage"));
const AccountsPage = lazy(() => import("@/features/accounts/AccountsPage"));
const AccountRecordPage = lazy(
  () => import("@/features/accounts/AccountRecordPage"),
);
const NeedsReviewPage = lazy(
  () => import("@/features/accounts/review/NeedsReviewPage"),
);
const ProspectsPage = lazy(() => import("@/features/prospects/ProspectsPage"));
const PhoneNotFoundPage = lazy(() => import("@/features/calls/PhoneNotFoundPage"));
const ProspectRecordPage = lazy(
  () => import("@/features/prospects/ProspectRecordPage"),
);
const DealsPage = lazy(() => import("@/features/deals/DealsPage"));
const DealRecordPage = lazy(() => import("@/features/deals/DealRecordPage"));
const PartnerLeadInboxPage = lazy(() => import("@/features/intake/PartnerLeadInboxPage"));
const PartnerAccountsPage = lazy(() => import("@/features/partners/PartnerAccountsPage"));
const PartnerAnalyticsPage = lazy(() => import("@/features/partners/PartnerAnalyticsPage"));
const PartnerMyNumbersPage = lazy(() => import("@/features/partners/PartnerMyNumbers"));
const PartnerPlanPage = lazy(() => import("@/features/partners/PartnerPlanPage"));
const PartnerAccountRecordPage = lazy(() => import("@/features/partners/PartnerAccountRecordPage"));
const SequencesPage = lazy(() => import("@/features/sequences/SequencesPage"));
const ReviewSendPage = lazy(() => import("@/features/outreach/ReviewSendPage"));
const SequencePage = lazy(() => import("@/features/sequences/SequencePage"));
const FactsPage = lazy(() => import("@/features/marketing/facts/FactsPage"));
const ClaimsPage = lazy(() => import("@/features/marketing/claims/ClaimsPage"));
const BacklogPage = lazy(() => import("@/features/marketing/backlog/BacklogPage"));
const PlanEntry = lazy(() => import("@/features/marketing/contentplan/PlanEntry"));
const ResearchPage = lazy(() => import("@/features/marketing/contentplan/ResearchPage"));
const LeadInboxPage = lazy(() => import("@/features/intake/LeadInboxPage"));
const NotFoundPage = lazy(() => import("@/app/NotFoundPage"));
const MarketingPage = lazy(() => import("@/features/marketing/MarketingPage"));
const MarketingRepliesPage = lazy(() => import("@/features/marketing/MarketingRepliesPage"));
const Tier1ReportPage = lazy(() => import("@/features/marketing/abm/Tier1ReportPage"));
const MarketingMyDayPage = lazy(() => import("@/features/marketing/myday/MyDayTabs"));
const MarketingTasksRedirect = lazy(() => import("@/features/marketing/myday/MarketingTasksRedirect"));
const ControlPanelPage = lazy(() => import("@/features/controlpanel/ControlPanelPage"));
const ConnectionsPage = lazy(() => import("@/features/marketing/connections/ConnectionsPage"));
const DataHealthPage = lazy(() => import("@/features/marketing/datahealth/DataHealthPage"));
const CampaignsSpendPage = lazy(() => import("@/features/marketing/demandoverview/CampaignsSpendPage"));
const OverviewPage = lazy(() => import("@/features/marketing/demandoverview/OverviewPage"));
const BudgetPage = lazy(() => import("@/features/marketing/budget/BudgetPage"));
const SendPage = lazy(() => import("@/features/marketing/platformsends/SendPage"));
const LeadScoringPage = lazy(() => import("@/features/marketing/leadscoring/LeadScoringPage"));
const GoalsPage = lazy(() => import("@/features/marketing/goals/GoalsPage"));
const WorkflowChannelsPage = lazy(() => import("@/features/marketing/workflows/WorkflowChannelsPage"));
const ChannelSetupPage = lazy(() => import("@/features/marketing/workflows/ChannelSetupPage"));
const ChannelReviewPage = lazy(() => import("@/features/marketing/channelreview/ChannelReviewPage"));
const ReviewSendRedirect = lazy(() => import("@/features/marketing/pieces/ReviewSendRedirect"));
const ContentApprovalLinkPage = lazy(() => import("@/features/contentApproval/ContentApprovalLinkPage"));
const ContentSequencesPage = lazy(() => import("@/features/marketing/sequences/SequencesPage"));
const PermissionsPage = lazy(() => import("@/features/marketing/permissions/PermissionsPage"));
const AdvocacyAsksPage = lazy(() => import("@/features/marketing/advocacy/AsksPage"));
const CommunityPage = lazy(() => import("@/features/marketing/community/CommunityPage"));
const AccountPagesPage = lazy(() => import("@/features/marketing/accountpages/AccountPagesPage"));
const DirectoriesPage = lazy(() => import("@/features/marketing/directories/DirectoriesPage"));
const PePartnersPage = lazy(() => import("@/features/marketing/pepartners/PePartnersPage"));
const PressTargetsPage = lazy(() => import("@/features/marketing/press/PressTargetsPage"));
const ShareKitPage = lazy(() => import("@/features/marketing/sharekit/ShareKitPage"));
const ExpansionPage = lazy(() => import("@/features/marketing/expansion/ExpansionPage"));
const CampaignsPage = lazy(() => import("@/features/marketing/campaigns/CampaignsPage"));
const PiecesPage = lazy(() => import("@/features/marketing/pieces/PiecesPage"));
const AiAnswersPage = lazy(() => import("@/features/marketing/organic/AiAnswersPage"));
const SiteAuditPage = lazy(() => import("@/features/marketing/organic/SiteAuditPage"));
const PiecePage = lazy(() => import("@/features/marketing/piecepage/PiecePage"));
const PublishSlotsPage = lazy(() => import("@/features/marketing/toolpublish/PublishSlotsPage"));
const MarketingCalendarPage = lazy(() => import("@/features/marketing/calendar/CalendarPage"));
const AnalyticsPage = lazy(() => import("@/features/analytics/AnalyticsPage"));
const SalesReviewPage = lazy(() => import("@/features/salesreview/SalesReviewPage"));
const OwnershipHealthPage = lazy(() => import("@/features/ownershiphealth/OwnershipHealthPage"));
const ReferenceRequestsPage = lazy(() => import("@/features/advocacy/ReferenceRequestsPage"));
const ReferencePoolPage = lazy(() => import("@/features/marketing/advocacy/reference/ReferencePoolPage"));
const MyDayPage = lazy(() => import("@/features/myday/MyDayPage"));
const EventDuringPage = lazy(() => import("@/features/events/during/DuringPage"));
const TasksPage = lazy(() => import("@/features/tasks/TasksPage"));
const MeetingsPage = lazy(() => import("@/features/meetings/MeetingsPage"));
const MeetingRecordPage = lazy(
  () => import("@/features/meetings/MeetingRecordPage"),
);
const SettingsPage = lazy(() => import("@/features/settings/SettingsPage"));
const SourcingPage = lazy(() => import("@/features/sourcing/SourcingPage"));
const PlanPage = lazy(() => import("@/features/plan/PlanPage"));
const InboxPage = lazy(() => import("@/features/inbox/InboxPage"));
const FeedbackPage = lazy(() => import("@/features/feedback/FeedbackPage"));
const TrainingLibraryPage = lazy(() => import("@/features/training/TrainingLibraryPage"));
const DayReviewPage = lazy(() => import("@/features/dealcycle/DayReviewPage"));
const RepHistoryPage = lazy(() => import("@/features/timeline/RepHistoryPage"));
// The UI kit gallery, in development only: a production build replaces import.meta.env.DEV with
// false, so this import is dead code and the gallery's chunk is never emitted.
const UiGallery = import.meta.env.DEV ? lazy(() => import("@/app/gallery/GalleryPage")) : null;

function ScrollToTop() {
  const { pathname } = useLocation();
  const navType = useNavigationType();
  useEffect(() => {
    if (navType === "PUSH") {
      window.scrollTo({ top: 0, behavior: "instant" as ScrollBehavior });
    }
  }, [pathname, navType]);
  return null;
}

// Page-level boundary inside the app shell: a crash in one page (or one
// widget on it) renders an inline error instead of blanking the sidebar, top
// bar and nav. It resets when the path changes, so navigating away recovers.
function RouteErrorBoundary() {
  const { pathname } = useLocation();
  return (
    <ErrorBoundary variant="route" resetKey={pathname}>
      <Outlet />
    </ErrorBoundary>
  );
}

export default function App() {
  return (
    <ErrorBoundary>
      <BrowserRouter>
        <AppProviders>
          <AuthProvider>
            <ScrollToTop />
            <Suspense fallback={<BootScreen />}>
              <Routes>
                <Route path="/login" element={<Login />} />
                <Route path="/auth/callback" element={<AuthCallback />} />
                {/* /dial is reached only via push notification taps — kept
                  outside ProtectedRoute so a rep can still dial even if
                  their session expired since the push was issued. */}
                <Route path="/dial" element={<Dial />} />
                {/* No sign-in: the gallery shows the UI kit with made-up data and calls no API. */}
                {UiGallery ? <Route path="/dev/ui" element={<UiGallery />} /> : null}

                <Route
                  path="/"
                  element={
                    <ProtectedRoute>
                      <RoleShell />
                    </ProtectedRoute>
                  }
                >
                  <Route element={<RouteErrorBoundary />}>
                    <Route index element={<HomeRedirect />} />
                    <Route path="approvals" element={<SharedHubPage><ApprovalsPage /></SharedHubPage>} />
                    <Route path="approvals/:id" element={<ApprovalRequestPage />} />
                    <Route path="events" element={<SharedHubPage><EventsPage /></SharedHubPage>} />
                    <Route path="events/spend" element={<SharedHubPage><EventSpendPage /></SharedHubPage>} />
                    <Route path="events/:id" element={<SharedHubPage><EventDetailPage /></SharedHubPage>} />
                    <Route path="my-day" element={<SalesPage><MyDayPage key="sales" /></SalesPage>} />
                    <Route path="pipeline" element={<PipelineRedirect />} />
                    <Route
                      path="import"
                      element={<AccountsRedirect importing />}
                    />
                    <Route path="companies" element={<AccountsRedirect />} />
                    <Route
                      path="account-sourcing"
                      element={<AccountsRedirect />}
                    />
                    <Route
                      path="account-sourcing/:id"
                      element={<AccountRedirect />}
                    />
                    <Route
                      path="account-sourcing/contacts/:id"
                      element={<ProspectRedirect />}
                    />
                    <Route path="companies/:id" element={<AccountRedirect />} />
                    <Route path="sales-sourcing" element={<SourcingPage key="sales" section="sales" />} />
                    <Route path="partner-sourcing" element={<PartnerPage><SourcingPage key="partner" section="partner" /></PartnerPage>} />
                    <Route path="accounts" element={<AccountsPage />} />
                    <Route
                      path="accounts/find"
                      element={<Navigate to="/accounts" replace />}
                    />
                    <Route
                      path="accounts/review"
                      element={<NeedsReviewPage />}
                    />
                    <Route
                      path="accounts/:id"
                      element={<AccountRecordPage />}
                    />
                    <Route path="prospects" element={<SalesPage><ProspectsPage key="sales" /></SalesPage>} />
                    <Route path="prospects/phone-not-found" element={<SalesPage><PhoneNotFoundPage /></SalesPage>} />
                    <Route path="prospects/:id" element={<SalesPage><ProspectRecordPage key="sales" /></SalesPage>} />
                    <Route path="contacts" element={<ProspectsRedirect />} />
                    <Route path="prospecting" element={<ProspectsRedirect />} />
                    <Route path="review-send" element={<SalesPage><ReviewSendPage key="sales" /></SalesPage>} />
                    <Route path="training" element={<TrainingLibraryPage />} />
                    {/* An approval link for one content piece: open to anyone signed in (an account owner is usually in Sales); it shows that one piece and two buttons. */}
                    <Route path="content-approval" element={<ContentApprovalLinkPage />} />
                    <Route path="day-review" element={<SalesPage><DayReviewPage key="sales" /></SalesPage>} />
                    <Route path="activity-history" element={<RepHistoryPage key="sales" />} />
                    <Route path="sequences" element={<SalesPage><SequencesPage key="sales" /></SalesPage>} />
                    <Route path="sequences/:id" element={<SalesPage><SequencePage key="sales" /></SalesPage>} />
                    {/* The Marketing workspace (W1): its home is the dashboard, and the lead inbox sits beside it. Both read the Sales-side data; the server refuses writes made from here. */}
                    <Route path="marketing" element={<WorkspacePage workspace="marketing"><MarketingPage /></WorkspacePage>} />
                    <Route path="marketing/my-day" element={<WorkspacePage workspace="marketing"><MarketingMyDayPage /></WorkspacePage>} />
                    <Route path="marketing/control" element={<Navigate to="/marketing/control/overview" replace />} />
                    <Route path="marketing/workflows" element={<WorkspacePage workspace="marketing"><WorkflowChannelsPage /></WorkspacePage>} />
                    <Route path="marketing/workflows/channels/:channelId" element={<WorkspacePage workspace="marketing"><ChannelSetupPage /></WorkspacePage>} />
                    <Route path="marketing/control/:tab" element={<WorkspacePage workspace="marketing"><ControlPanelPage /></WorkspacePage>} />
                    <Route path="marketing/workflows/goals" element={<WorkspacePage workspace="marketing"><GoalsPage /></WorkspacePage>} />
                    <Route path="marketing/workflows/connections" element={<WorkspacePage workspace="marketing"><ConnectionsPage /></WorkspacePage>} />
                    <Route path="marketing/workflows/data-health" element={<WorkspacePage workspace="marketing"><DataHealthPage /></WorkspacePage>} />
                    <Route path="marketing/workflows/lead-scoring" element={<WorkspacePage workspace="marketing"><LeadScoringPage /></WorkspacePage>} />
                    <Route path="marketing/workflows/campaigns-and-spend" element={<WorkspacePage workspace="marketing"><CampaignsSpendPage /></WorkspacePage>} />
                    <Route path="marketing/workflows/overview" element={<WorkspacePage workspace="marketing"><OverviewPage /></WorkspacePage>} />
                    <Route path="marketing/workflows/budget" element={<WorkspacePage workspace="marketing"><BudgetPage /></WorkspacePage>} />
                    <Route path="marketing/workflows/send-to-platforms" element={<WorkspacePage workspace="marketing"><SendPage /></WorkspacePage>} />
                    <Route path="marketing/review" element={<Navigate to="/marketing/review/weekly" replace />} />
                    <Route path="marketing/review/:tab" element={<WorkspacePage workspace="marketing"><ChannelReviewPage /></WorkspacePage>} />
                    <Route path="marketing/calendar" element={<WorkspacePage workspace="marketing"><MarketingCalendarPage /></WorkspacePage>} />
                    <Route path="marketing/tasks" element={<MarketingTasksRedirect />} />
                    <Route path="marketing/review-send" element={<WorkspacePage workspace="marketing"><ReviewSendRedirect /></WorkspacePage>} />
                    <Route path="marketing/campaigns" element={<WorkspacePage workspace="marketing"><CampaignsPage /></WorkspacePage>} />
                    <Route path="marketing/publish" element={<PublishRedirect />} />
                    <Route path="marketing/pieces" element={<WorkspacePage workspace="marketing"><PiecesPage /></WorkspacePage>} />
                    <Route path="marketing/organic/ai-answers" element={<WorkspacePage workspace="marketing"><AiAnswersPage /></WorkspacePage>} />
                    <Route path="marketing/organic/site-audit" element={<WorkspacePage workspace="marketing"><SiteAuditPage /></WorkspacePage>} />
                    <Route path="marketing/content/pieces" element={<ContentPiecesRedirect />} />
                    <Route path="marketing/pieces/:id" element={<WorkspacePage workspace="marketing"><PiecePage /></WorkspacePage>} />
                    <Route path="marketing/publish-slots" element={<WorkspacePage workspace="marketing"><PublishSlotsPage /></WorkspacePage>} />
                    <Route path="marketing/sequences" element={<WorkspacePage workspace="marketing"><ContentSequencesPage /></WorkspacePage>} />
                    {/* Events is one shared page (/events); a Marketing-style path for it lands there instead of a dead end. */}
                    <Route path="marketing/events" element={<Navigate to="/events" replace />} />
                    <Route path="marketing/events/:id" element={<EventRedirect />} />
                    <Route path="marketing/permissions" element={<WorkspacePage workspace="marketing"><PermissionsPage /></WorkspacePage>} />
                    <Route path="marketing/advocacy-asks" element={<WorkspacePage workspace="marketing"><AdvocacyAsksPage /></WorkspacePage>} />
                    <Route path="marketing/reference" element={<WorkspacePage workspace="marketing"><ReferencePoolPage /></WorkspacePage>} />
                    <Route path="marketing/community" element={<WorkspacePage workspace="marketing"><CommunityPage /></WorkspacePage>} />
                    <Route path="marketing/account-pages" element={<WorkspacePage workspace="marketing"><AccountPagesPage /></WorkspacePage>} />
                    <Route path="marketing/directories" element={<WorkspacePage workspace="marketing"><DirectoriesPage /></WorkspacePage>} />
                    <Route path="marketing/pe-partners" element={<WorkspacePage workspace="marketing"><PePartnersPage /></WorkspacePage>} />
                    <Route path="marketing/press-targets" element={<WorkspacePage workspace="marketing"><PressTargetsPage /></WorkspacePage>} />
                    <Route path="marketing/share-kit" element={<WorkspacePage workspace="marketing"><ShareKitPage /></WorkspacePage>} />
                    {/* The same kit for everyone else: read-only (the server decides who edits). */}
                    <Route path="share-kit" element={<ShareKitPage />} />
                    <Route path="marketing/expansion" element={<WorkspacePage workspace="marketing"><ExpansionPage /></WorkspacePage>} />
                    <Route path="marketing/approved-facts" element={<WorkspacePage workspace="marketing"><FactsPage /></WorkspacePage>} />
                    <Route path="marketing/competitor-claims" element={<WorkspacePage workspace="marketing"><ClaimsPage /></WorkspacePage>} />
                    <Route path="marketing/backlog" element={<WorkspacePage workspace="marketing"><BacklogPage /></WorkspacePage>} />
                    <Route path="marketing/content/plan" element={<WorkspacePage workspace="marketing"><PlanEntry /></WorkspacePage>} />
                    <Route path="marketing/content/research" element={<WorkspacePage workspace="marketing"><ResearchPage /></WorkspacePage>} />
                    <Route path="marketing/newsletter" element={<Navigate to="/marketing/replies" replace />} />
                    <Route path="marketing/newsletter-replies" element={<Navigate to="/marketing/replies" replace />} />
                    <Route path="marketing/replies" element={<WorkspacePage workspace="marketing"><MarketingRepliesPage /></WorkspacePage>} />
                    <Route path="marketing/tier1-report" element={<WorkspacePage workspace="marketing"><Tier1ReportPage /></WorkspacePage>} />
                    <Route path="marketing/inbound" element={<WorkspacePage workspace="marketing"><LeadInboxPage /></WorkspacePage>} />
                    <Route
                      path="marketing-inbound"
                      element={<LeadInboxPage />}
                    />
                    {/* The lead inbox is Marketing inbound's landing page (14 Nov); the numbers moved to Insights. */}
                    <Route
                      path="marketing-inbound/inbox"
                      element={<Navigate to="/marketing-inbound" replace />}
                    />
                    <Route
                      path="marketing-dashboard"
                      element={<MarketingPage />}
                    />
                    <Route
                      path="marketing-inbound/overall"
                      element={<Navigate to="/marketing-dashboard" replace />}
                    />
                    <Route
                      path="marketing-inbound/funnel"
                      element={<Navigate to="/marketing-dashboard" replace />}
                    />
                    {/* The classic Marketing Inbound's later names for its report tab. */}
                    <Route
                      path="marketing-inbound/report"
                      element={<Navigate to="/marketing-dashboard" replace />}
                    />
                    <Route
                      path="marketing-inbound/record"
                      element={<Navigate to="/marketing-dashboard" replace />}
                    />
                    <Route
                      path="marketing-inbound/accounts"
                      element={<AccountsRedirect origin="marketing" />}
                    />
                    <Route
                      path="marketing-inbound/prospects"
                      element={<ProspectsRedirect origin="marketing" />}
                    />
                    <Route path="contacts/:id" element={<ProspectRedirect />} />
                    <Route path="meetings" element={<SalesPage><MeetingsPage key="sales" /></SalesPage>} />
                    <Route
                      path="meetings/manage"
                      element={<MeetingsRedirect />}
                    />
                    <Route
                      path="pre-meeting-assistance"
                      element={<MeetingsRedirect />}
                    />
                    <Route path="meetings/:id" element={<SalesPage><MeetingRecordPage key="sales" /></SalesPage>} />
                    <Route path="deals" element={<SalesPage><DealsPage key="sales" /></SalesPage>} />
                    <Route path="deals/:id" element={<SalesPage><DealRecordPage key="sales" /></SalesPage>} />
                    {/* Partnerships (spec 46.3): the sales pages, reading partner rows. */}
                    <Route path="partners" element={<Navigate to="/partners/my-day" replace />} />
                    <Route path="partners/accounts" element={<PartnerPage><PartnerAccountsPage /></PartnerPage>} />
                    <Route path="partners/accounts/:id" element={<PartnerPage><PartnerAccountRecordPage /></PartnerPage>} />
                    <Route path="partners/deals" element={<PartnerPage><DealsPage key="partner" /></PartnerPage>} />
                    <Route path="partners/deals/:id" element={<PartnerPage><DealRecordPage key="partner" /></PartnerPage>} />
                    <Route path="partners/pricing" element={<PartnerPage><PricingPage key="partner" /></PartnerPage>} />
                    <Route path="partners/data-room" element={<PartnerPage><DataRoomPage key="partner" /></PartnerPage>} />
                    <Route path="partners/prospects" element={<PartnerPage><ProspectsPage key="partner" /></PartnerPage>} />
                    <Route path="partners/prospects/:id" element={<PartnerPage><ProspectRecordPage key="partner" /></PartnerPage>} />
                    <Route path="partners/review-send" element={<PartnerPage><ReviewSendPage key="partner" /></PartnerPage>} />
                    <Route path="partners/sequences" element={<PartnerPage><SequencesPage key="partner" /></PartnerPage>} />
                    <Route path="partners/sequences/:id" element={<PartnerPage><SequencePage key="partner" /></PartnerPage>} />
                    <Route path="partners/day-review" element={<PartnerPage><DayReviewPage key="partner" /></PartnerPage>} />
                    <Route path="partners/activity-history" element={<PartnerPage><RepHistoryPage key="partner" /></PartnerPage>} />
                    <Route path="partners/my-day" element={<PartnerPage><MyDayPage key="partner" /></PartnerPage>} />
                    <Route path="partners/meetings" element={<PartnerPage><MeetingsPage key="partner" /></PartnerPage>} />
                    <Route path="partners/meetings/:id" element={<PartnerPage><MeetingRecordPage key="partner" /></PartnerPage>} />
                    <Route path="partners/tasks" element={<PartnerPage><TasksPage key="partner" /></PartnerPage>} />
                    <Route path="partners/marketing-inbound" element={<PartnerPage><PartnerLeadInboxPage /></PartnerPage>} />
                    <Route path="partners/analytics" element={<PartnerPage><PartnerAnalyticsPage /></PartnerPage>} />
                    <Route path="partners/my-numbers" element={<PartnerPage><PartnerMyNumbersPage /></PartnerPage>} />
                    <Route path="partners/plan" element={<PartnerPage><PartnerPlanPage /></PartnerPage>} />
                    <Route path="sales-analytics" element={<AnalyticsPage />} />
                    <Route path="sales-review" element={<SalesReviewPage />} />
                    <Route path="ownership-health" element={<OwnershipHealthPage />} />
                    <Route path="reference-requests" element={<ReferenceRequestsPage />} />
                    <Route
                      path="sales-analytics/:tab"
                      element={<AnalyticsPage />}
                    />
                    <Route path="plan" element={<PlanPage view="mine" />} />
                    <Route
                      path="plan/team"
                      element={<PlanPage view="team" />}
                    />
                    <Route
                      path="plan/people/:id"
                      element={<PlanPage view="person" />}
                    />
                    <Route path="inbox" element={<InboxPage />} />
                    <Route path="feedback" element={<FeedbackPage />} />
                    <Route path="tasks" element={<SalesPage><TasksPage key="sales" /></SalesPage>} />
                    <Route path="events/during" element={<SharedHubPage><EventDuringPage /></SharedHubPage>} />
                    <Route path="data-room" element={<SalesPage><DataRoomPage key="sales" /></SalesPage>} />
                    <Route path="pricing" element={<SalesPage><PricingPage key="sales" /></SalesPage>} />
                    <Route
                      path="team"
                      element={<Navigate to="/settings/team" replace />}
                    />
                    <Route path="settings" element={<SettingsPage />} />
                    <Route
                      path="settings/:section"
                      element={<SettingsPage />}
                    />
                    <Route path="*" element={<NotFoundPage />} />
                  </Route>
                </Route>
              </Routes>
            </Suspense>
          </AuthProvider>
        </AppProviders>
      </BrowserRouter>
    </ErrorBoundary>
  );
}
