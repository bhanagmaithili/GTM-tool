import type {
  AngelInvestor,
  AngelMapping,
  AssignmentUpdate,
  AssignmentUploadResult,
  ClickUpCrmSettings,
  Company,
  Contact,
  DealStageSettings,
  ExecutionTrackerItem,
  ExecutionTrackerSummary,
  GmailSyncSettings,
  GlobalSearchResponse,
  OutreachContentSettings,
  PipelineSummarySettings,
  PreMeetingAutomationSettings,
  ProspectStageSettings,
  ReportSenderSettings,
  RolePermissionsSettings,
  SalesReportSettings,
  SalesReportRunResult,
  SalesResource,
  DataRoomCategory,
  DataRoomItem,
  SyncScheduleSettings,
  TaskComment,
  TaskItem,
  TaskWorkspaceItem,
  TeamActivityReportSettings,
  User,
  WeeklyDigestSettings,
} from "../../types";
import { BASE, request, requestList, requestPaginated, requestWithHeaders } from "./core";

export const tasksApi = {
  listDetailed: async (
    entityType: "company" | "contact" | "deal",
    entityId: string,
    includeClosed = true,
    refreshMode: "auto" | "force" | "none" = "auto",
  ) => {
    // Through the shared helper: a 401 shows the sign-in prompt instead of
    // navigating away from whatever the rep was typing.
    const { data, headers } = await requestWithHeaders<TaskItem[]>(
      `/api/v1/tasks/?entity_type=${encodeURIComponent(entityType)}&entity_id=${encodeURIComponent(entityId)}&include_closed=${includeClosed ? "true" : "false"}&refresh_mode=${refreshMode}`,
    );
    return {
      items: data,
      refreshMode: headers.get("X-Beacon-Refresh-Mode") ?? "skipped",
    };
  },
  list: async (
    entityType: "company" | "contact" | "deal",
    entityId: string,
    includeClosed = true,
    refreshMode: "auto" | "force" | "none" = "auto",
  ) => {
    const result = await tasksApi.listDetailed(entityType, entityId, includeClosed, refreshMode);
    return result.items;
  },
  workspace: (params?: {
    includeClosed?: boolean;
    taskType?: "manual" | "system";
    entityType?: "company" | "contact" | "deal";
    dealId?: string;
    scope?: "mine" | "team";
    source?: string;
    sequenceId?: string;
    // Closed tasks are paged on the server (newest first, 200 by default);
    // open tasks always come back in full.
    closedLimit?: number;
    closedOffset?: number;
  }) => {
    const search = new URLSearchParams();
    search.set("include_closed", params?.includeClosed ? "true" : "false");
    if (params?.taskType) search.set("task_type", params.taskType);
    if (params?.entityType) search.set("entity_type", params.entityType);
    if (params?.dealId) search.set("deal_id", params.dealId);
    if (params?.scope) search.set("scope", params.scope);
    if (params?.source) search.set("source", params.source);
    if (params?.sequenceId) search.set("sequence_id", params.sequenceId);
    if (params?.closedLimit) search.set("closed_limit", String(params.closedLimit));
    if (params?.closedOffset) search.set("closed_offset", String(params.closedOffset));
    return requestWithHeaders<TaskWorkspaceItem[]>(`/api/v1/tasks/workspace?${search}`).then(({ data, headers }) => {
      const total = Number(headers.get("X-Beacon-Closed-Total"));
      return { items: data, closedTotal: Number.isFinite(total) && headers.has("X-Beacon-Closed-Total") ? total : null };
    });
  },
  create: (data: {
    entity_type: "company" | "contact" | "deal";
    entity_id: string;
    title: string;
    description?: string;
    priority?: "low" | "medium" | "high";
    due_at?: string;
    assigned_role?: "admin" | "ae" | "sdr";
    assigned_to_id?: string;
  }) =>
    request<TaskItem>("/api/v1/tasks/", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  update: (id: string, data: {
    title?: string;
    description?: string;
    priority?: "low" | "medium" | "high";
    due_at?: string | null;
    status?: "open" | "completed" | "dismissed";
    assigned_role?: "admin" | "ae" | "sdr" | null;
    assigned_to_id?: string | null;
  }) =>
    request<TaskItem>(`/api/v1/tasks/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),
  addComment: (id: string, body: string) =>
    request<TaskComment>(`/api/v1/tasks/${id}/comments`, {
      method: "POST",
      body: JSON.stringify({ body }),
    }),
  accept: (id: string) =>
    request<TaskItem>(`/api/v1/tasks/${id}/accept`, {
      method: "POST",
    }),
  remove: (id: string) =>
    request<void>(`/api/v1/tasks/${id}`, {
      method: "DELETE",
    }),
  countOpen: () =>
    request<{ open: number }>("/api/v1/tasks/count"),
};

export type AnalyticsSettings = {
  weekly_targets: Record<string, Record<string, number>>;
  monthly_targets: Record<string, Record<string, number>>;
  rag_bands: { green_min: number; amber_min: number };
  stuck_thresholds_days: Record<string, number>;
  stage_probabilities: Record<string, number>;
  conversion_transitions: Array<{ from: string; to: string }>;
  workspace_timezone: string;
  email_reply_lookback_days: number;
  stage_change_alert_emails?: string[];
};

// Settings reads and writes the stage-change alert list here. The analytics
// pages read these endpoints through shared/api/legacyPerformance.ts.
export const performanceApi = {
  getSettings: () => request<AnalyticsSettings>("/api/v1/performance/settings"),
  updateSettings: (patch: Partial<AnalyticsSettings>) =>
    request<AnalyticsSettings>("/api/v1/performance/settings", {
      method: "PUT",
      body: JSON.stringify(patch),
    }),
};

// ── Global search ─────────────────────────────────────────────────────────────

export const globalSearchApi = {
  search: (query: string) =>
    request<GlobalSearchResponse>(`/api/v1/search/global?q=${encodeURIComponent(query)}`),
};

export const resourcesApi = {
  list: (skip = 0, limit = 50, category?: string, module?: string, q?: string) => {
    const params = new URLSearchParams({ skip: String(skip), limit: String(limit) });
    if (category) params.set("category", category);
    if (module) params.set("module", module);
    if (q) params.set("q", q);
    return requestPaginated<SalesResource>(`/api/v1/resources?${params}`);
  },
  get: (id: string) => request<SalesResource>(`/api/v1/resources/${id}`),
  create: (data: {
    title: string;
    category: string;
    description?: string;
    content: string;
    tags?: string[];
    modules?: string[];
  }) =>
    request<SalesResource>("/api/v1/resources", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),
  upload: (file: File, meta: {
    title: string;
    category: string;
    description?: string;
    tags?: string[];
    modules?: string[];
  }) => {
    const form = new FormData();
    form.append("file", file);
    form.append("title", meta.title);
    form.append("category", meta.category);
    if (meta.description) form.append("description", meta.description);
    form.append("tags", JSON.stringify(meta.tags ?? []));
    form.append("modules", JSON.stringify(meta.modules ?? []));
    return request<SalesResource>("/api/v1/resources/upload", {
      method: "POST",
      body: form,
    });
  },
  update: (id: string, data: Partial<{
    title: string;
    category: string;
    description: string;
    content: string;
    tags: string[];
    modules: string[];
    is_active: boolean;
  }>) =>
    request<SalesResource>(`/api/v1/resources/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    }),
  delete: (id: string) =>
    request<void>(`/api/v1/resources/${id}`, { method: "DELETE" }),
  options: () =>
    request<{ categories: string[]; modules: string[] }>("/api/v1/resources/meta/options"),
};

export const dataRoomApi = {
  list: (category: DataRoomCategory) => {
    const qs = new URLSearchParams({ category });
    return request<DataRoomItem[]>(`/api/v1/data-room/items?${qs}`);
  },
  create: (data: {
    category: DataRoomCategory;
    title: string;
    embed_url: string;
    thumbnail_url?: string | null;
  }) =>
    request<DataRoomItem>("/api/v1/data-room/items", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  remove: (id: string) =>
    request<void>(`/api/v1/data-room/items/${id}`, { method: "DELETE" }),
};

export const authApi = {
  me: () => request<User>("/api/v1/auth/me"),
  // Resolve /me against an explicit token (used to rehydrate the real
  // superadmin identity while an impersonation token is the active one).
  meWithToken: (token: string) =>
    request<User>("/api/v1/auth/me", { headers: { Authorization: `Bearer ${token}` } }),
  // Superadmin-only: returns a read-only token + the target user record.
  impersonate: (userId: string) =>
    request<{ token: string; user: User }>("/api/v1/auth/impersonate", {
      method: "POST",
      body: JSON.stringify({ user_id: userId }),
    }),
  googleLoginUrl: () => `${BASE}/api/v1/auth/google/login`,
  listAllUsers: () => request<User[]>("/api/v1/auth/users/all"),
  listUsers: () => request<User[]>("/api/v1/auth/users"),
  createUser: (data: { email: string; name: string; role: string }) =>
    request<User>("/api/v1/auth/users", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  updateUser: (userId: string, data: { name?: string; role?: string; is_active?: boolean }) =>
    request<User>(`/api/v1/auth/users/${userId}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),
  seedUsers: (users: { email: string; name: string; role?: string }[]) =>
    request<{ created: number; skipped: number; users: User[] }>("/api/v1/auth/users/seed", {
      method: "POST",
      body: JSON.stringify({ users }),
    }),
  deleteUser: (userId: string) =>
    request<{ status: string; user_id: string }>(`/api/v1/auth/users/${userId}`, {
      method: "DELETE",
    }),
};

export const angelMappingApi = {
  listInvestors: () =>
    request<AngelInvestor[]>("/api/v1/angel-mapping/investors?limit=500"),
  getInvestor: (id: string) =>
    request<AngelInvestor>(`/api/v1/angel-mapping/investors/${id}`),
  createInvestor: (data: Partial<AngelInvestor>) =>
    request<AngelInvestor>("/api/v1/angel-mapping/investors", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  updateInvestor: (id: string, data: Partial<AngelInvestor>) =>
    request<AngelInvestor>(`/api/v1/angel-mapping/investors/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),
  deleteInvestor: (id: string) =>
    request<void>(`/api/v1/angel-mapping/investors/${id}`, { method: "DELETE" }),

  listMappings: (params?: {
    contact_id?: string;
    company_id?: string;
    angel_investor_id?: string;
    min_strength?: number;
  }) => {
    const qs = new URLSearchParams();
    qs.set("limit", "500");
    if (params?.contact_id) qs.set("contact_id", params.contact_id);
    if (params?.company_id) qs.set("company_id", params.company_id);
    if (params?.angel_investor_id) qs.set("angel_investor_id", params.angel_investor_id);
    if (params?.min_strength) qs.set("min_strength", String(params.min_strength));
    return request<AngelMapping[]>(`/api/v1/angel-mapping/mappings?${qs}`);
  },
  createMapping: (data: {
    contact_id: string;
    company_id?: string;
    angel_investor_id: string;
    strength: number;
    rank: number;
    connection_path?: string;
    why_it_works?: string;
    recommended_strategy?: string;
  }) =>
    request<AngelMapping>("/api/v1/angel-mapping/mappings", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  updateMapping: (id: string, data: Partial<AngelMapping>) =>
    request<AngelMapping>(`/api/v1/angel-mapping/mappings/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),
  deleteMapping: (id: string) =>
    request<void>(`/api/v1/angel-mapping/mappings/${id}`, { method: "DELETE" }),

  bulkImport: (rows: Array<Record<string, unknown>>) =>
    request<{
      investors_created: number;
      mappings_created: number;
      companies_updated: number;
      errors: string[];
    }>("/api/v1/angel-mapping/import", {
      method: "POST",
      body: JSON.stringify({ rows }),
    }),
};

export const assignmentsApi = {
  assignCompany: (companyId: string, userId: string | null, role: "ae" | "sdr" = "ae") =>
    request<Company>(`/api/v1/assignments/company/${companyId}`, {
      method: "PATCH",
      body: JSON.stringify({ user_id: userId, role }),
    }),
  assignContact: (contactId: string, userId: string | null, role: "ae" | "sdr" = "ae") =>
    request<Contact>(`/api/v1/assignments/contact/${contactId}`, {
      method: "PATCH",
      body: JSON.stringify({ user_id: userId, role }),
    }),
  bulkAssignCompanies: (ids: string[], userId: string | null, role: "ae" | "sdr" = "ae") =>
    request<{ updated: number; skipped?: number; user_id: string | null; role?: "ae" | "sdr" }>("/api/v1/assignments/bulk-companies", {
      method: "PATCH",
      body: JSON.stringify({ ids, user_id: userId, role }),
    }),
  bulkAssignContacts: (ids: string[], userId: string | null, role: "ae" | "sdr" = "ae") =>
    request<{ updated: number; skipped?: number; user_id: string | null; role?: "ae" | "sdr" }>("/api/v1/assignments/bulk-contacts", {
      method: "PATCH",
      body: JSON.stringify({ ids, user_id: userId, role }),
    }),
  // Assign EVERY prospect matching the given filter query string (the same
  // params buildContactQuery produces for the list/export). expectedTotal is
  // the count the rep confirmed — the server 409s if the set changed size.
  assignContactsByFilter: (
    filterQuery: URLSearchParams,
    userId: string | null,
    role: "ae" | "sdr",
    expectedTotal: number,
  ) =>
    request<{
      matched: number;
      updated: number;
      skipped: number;
      companies_backfilled: number;
    }>(`/api/v1/assignments/contacts/by-filter?${filterQuery.toString()}`, {
      method: "PATCH",
      body: JSON.stringify({ user_id: userId, role, expected_total: expectedTotal }),
    }),
  // The SAME file is posted for the preview and the apply, so the server always
  // re-derives the plan instead of trusting one sent back by the browser.
  bulkAssignUpload: (file: File, dryRun: boolean) => {
    const form = new FormData();
    form.append("file", file);
    return request<AssignmentUploadResult>(
      `/api/v1/assignments/bulk-upload?dry_run=${dryRun ? "true" : "false"}`,
      { method: "POST", body: form },
    );
  },
};

export const executionTrackerApi = {
  listItems: (params?: {
    skip?: number;
    limit?: number;
    assigneeId?: string;
    entityType?: "company" | "contact" | "deal";
    progressState?: string;
    needsUpdateOnly?: boolean;
    q?: string;
  }) => {
    const search = new URLSearchParams({
      skip: String(params?.skip ?? 0),
      limit: String(params?.limit ?? 25),
    });
    if (params?.assigneeId) search.set("assignee_id", params.assigneeId);
    if (params?.entityType) search.set("entity_type", params.entityType);
    if (params?.progressState) search.set("progress_state", params.progressState);
    if (params?.needsUpdateOnly) search.set("needs_update_only", "true");
    if (params?.q) search.set("q", params.q);
    return requestPaginated<ExecutionTrackerItem>(`/api/v1/execution-tracker/items?${search}`);
  },
  summary: (params?: {
    assigneeId?: string;
    entityType?: "company" | "contact" | "deal";
    progressState?: string;
    needsUpdateOnly?: boolean;
    q?: string;
  }) => {
    const search = new URLSearchParams();
    if (params?.assigneeId) search.set("assignee_id", params.assigneeId);
    if (params?.entityType) search.set("entity_type", params.entityType);
    if (params?.progressState) search.set("progress_state", params.progressState);
    if (params?.needsUpdateOnly) search.set("needs_update_only", "true");
    if (params?.q) search.set("q", params.q);
    return request<ExecutionTrackerSummary>(`/api/v1/execution-tracker/summary${search.toString() ? `?${search}` : ""}`);
  },
  getUpdates: (entityType: string, entityId: string, assignmentRole: string) =>
    request<AssignmentUpdate[]>(
      `/api/v1/execution-tracker/items/${entityType}/${entityId}/updates?assignment_role=${encodeURIComponent(assignmentRole)}`
    ),
  createUpdate: (data: {
    entity_type: "company" | "contact" | "deal";
    entity_id: string;
    assignment_role: "owner" | "ae" | "sdr";
    progress_state: string;
    confidence: string;
    buyer_signal: string;
    blocker_type: string;
    last_touch_type: string;
    summary: string;
    next_step: string;
    next_step_due_date?: string;
    blocker_detail?: string;
  }) =>
    request<AssignmentUpdate>("/api/v1/execution-tracker/updates", {
      method: "POST",
      body: JSON.stringify(data),
    }),
};

export interface JobHealthRow {
  beat_name: string;
  task: string;
  schedule: string;
  last_run_at: string | null;
  last_success_at: string | null;
  /** When the job last did real work, as opposed to running and skipping. */
  last_effective_at: string | null;
  /** Why the last run did nothing, e.g. "gmail not connected". */
  last_skip_reason: string | null;
  last_status: string | null;
  last_error: string | null;
  last_duration_ms: number | null;
  runs_total: number;
  failures_total: number;
  skips_total: number;
  /** "idle" = running on schedule but deliberately doing nothing. */
  staleness: "ok" | "idle" | "stale" | "failing" | "unknown";
}
export interface JobHealthResponse {
  jobs: JobHealthRow[];
  as_of: string;
}

export const settingsApi = {
  // Admin-only: scheduled-job health for the System Health panel.
  getJobHealth: () => request<JobHealthResponse>("/api/v1/admin/job-health"),
  getOutreach: () =>
    request<{ step_delays: number[]; steps_count: number; steps: Array<{ step_number: number; day: number; channel: "email" | "call" | "linkedin" }> }>("/api/v1/settings/outreach"),
  updateOutreach: (steps: Array<{ step_number: number; day: number; channel: "email" | "call" | "linkedin" }>) =>
    request<{ step_delays: number[]; steps_count: number; steps: Array<{ step_number: number; day: number; channel: "email" | "call" | "linkedin" }> }>("/api/v1/settings/outreach", {
      method: "PATCH",
      body: JSON.stringify({ steps }),
    }),
  getOutreachContent: () =>
    request<OutreachContentSettings>("/api/v1/settings/outreach-content"),
  updateOutreachContent: (config: OutreachContentSettings) =>
    request<OutreachContentSettings>("/api/v1/settings/outreach-content", {
      method: "PATCH",
      body: JSON.stringify(config),
    }),
  getPipelineSummarySettings: () =>
    request<PipelineSummarySettings>("/api/v1/settings/pipeline-summary"),
  updatePipelineSummarySettings: (config: PipelineSummarySettings) =>
    request<PipelineSummarySettings>("/api/v1/settings/pipeline-summary", {
      method: "PATCH",
      body: JSON.stringify(config),
    }),
  getDealStages: () =>
    request<DealStageSettings>("/api/v1/settings/deal-stages"),
  updateDealStages: (config: DealStageSettings) =>
    request<DealStageSettings>("/api/v1/settings/deal-stages", {
      method: "PATCH",
      body: JSON.stringify(config),
    }),
  getProspectStages: () =>
    request<ProspectStageSettings>("/api/v1/settings/prospect-stages"),
  updateProspectStages: (config: ProspectStageSettings) =>
    request<ProspectStageSettings>("/api/v1/settings/prospect-stages", {
      method: "PATCH",
      body: JSON.stringify(config),
    }),
  getClickUpCrmSettings: () =>
    request<ClickUpCrmSettings>("/api/v1/settings/clickup-crm"),
  updateClickUpCrmSettings: (config: ClickUpCrmSettings) =>
    request<ClickUpCrmSettings>("/api/v1/settings/clickup-crm", {
      method: "PATCH",
      body: JSON.stringify(config),
    }),
  getRolePermissions: () =>
    request<RolePermissionsSettings>("/api/v1/settings/role-permissions"),
  updateRolePermissions: (config: RolePermissionsSettings) =>
    request<RolePermissionsSettings>("/api/v1/settings/role-permissions", {
      method: "PATCH",
      body: JSON.stringify(config),
    }),
  getPreMeetingAutomation: () =>
    request<PreMeetingAutomationSettings>("/api/v1/settings/pre-meeting-automation"),
  updatePreMeetingAutomation: (config: PreMeetingAutomationSettings) =>
    request<PreMeetingAutomationSettings>("/api/v1/settings/pre-meeting-automation", {
      method: "PATCH",
      body: JSON.stringify(config),
    }),
  runPreMeetingAutomationNow: () =>
    request<{ checked: number; generated: number; emailed: number; skipped: number }>("/api/v1/settings/pre-meeting-automation/run-now", {
      method: "POST",
    }),
  getGmailSync: () =>
    request<GmailSyncSettings>("/api/v1/settings/email-sync"),
  updateGmailInbox: (inbox: string) =>
    request<GmailSyncSettings>("/api/v1/settings/email-sync", {
      method: "PATCH",
      body: JSON.stringify({ inbox }),
    }),
  getGmailConnectUrl: () =>
    request<{ url: string }>("/api/v1/settings/email-sync/google/connect-url"),
  disconnectGmail: () =>
    request<{ status: string }>("/api/v1/settings/email-sync/google", {
      method: "DELETE",
    }),
  triggerEmailSync: () =>
    request<{ status: string; task_id?: string; message?: string }>("/api/v1/email-sync/trigger", {
      method: "POST",
    }),
  getReportSender: () =>
    request<ReportSenderSettings>("/api/v1/settings/report-sender"),
  updateReportSender: (sender_email: string) =>
    request<ReportSenderSettings>("/api/v1/settings/report-sender", {
      method: "PATCH",
      body: JSON.stringify({ sender_email }),
    }),
  getReportSenderConnectUrl: () =>
    request<{ url: string }>("/api/v1/settings/report-sender/google/connect-url"),
  disconnectReportSender: () =>
    request<{ status: string }>("/api/v1/settings/report-sender/google", {
      method: "DELETE",
    }),
  getSalesReportSettings: () =>
    request<SalesReportSettings>("/api/v1/settings/sales-report"),
  updateSalesReportSettings: (data: Partial<SalesReportSettings>) =>
    request<SalesReportSettings>("/api/v1/settings/sales-report", {
      method: "PATCH",
      body: JSON.stringify(data),
    }),
  getIndiaSalesReportSettings: () =>
    request<SalesReportSettings>("/api/v1/settings/sales-report/india"),
  updateIndiaSalesReportSettings: (data: Partial<SalesReportSettings>) =>
    request<SalesReportSettings>("/api/v1/settings/sales-report/india", {
      method: "PATCH",
      body: JSON.stringify(data),
    }),
  sendSalesReportTest: () =>
    request<{ report_date: string; report_type: string; recipients: string[]; send_results?: Array<Record<string, unknown>> }>("/api/v1/sales-reports/us-pod-call-report/send", {
      method: "POST",
    }),
  getWeeklyDigestSettings: () =>
    request<WeeklyDigestSettings>("/api/v1/settings/weekly-digest"),
  updateWeeklyDigestSettings: (data: Partial<WeeklyDigestSettings>) =>
    request<WeeklyDigestSettings>("/api/v1/settings/weekly-digest", {
      method: "PATCH",
      body: JSON.stringify(data),
    }),
  sendWeeklyDigestTest: () =>
    request<{ period_start: string; period_end: string; recipients: string[]; send_results?: Array<Record<string, unknown>> }>("/api/v1/sales-reports/weekly-digest/send", {
      method: "POST",
    }),
  getTeamActivityReportSettings: () =>
    request<TeamActivityReportSettings>("/api/v1/settings/team-activity-report"),
  updateTeamActivityReportSettings: (data: Partial<TeamActivityReportSettings>) =>
    request<TeamActivityReportSettings>("/api/v1/settings/team-activity-report", {
      method: "PATCH",
      body: JSON.stringify(data),
    }),
  sendTeamActivityReportTest: () =>
    request<{ period_start: string; period_end: string; send_results?: Array<Record<string, unknown>> }>("/api/v1/settings/team-activity-report/send-test", {
      method: "POST",
    }),
  previewUsPodCallReport: (params: {
    reportType: "daily" | "weekly" | "month_to_date" | "prior_quarter" | "custom";
    date?: string;
    periodStart?: string;
    periodEnd?: string;
  }) => {
    const search = new URLSearchParams({ report_type: params.reportType });
    if (params.date) search.set("date", params.date);
    if (params.periodStart) search.set("period_start", params.periodStart);
    if (params.periodEnd) search.set("period_end", params.periodEnd);
    return request<SalesReportRunResult>(`/api/v1/sales-reports/us-pod-call-report?${search}`);
  },
  sendUsPodCallReport: (params: {
    reportType: "daily" | "weekly" | "month_to_date" | "prior_quarter" | "custom";
    recipient: string;
    date?: string;
    periodStart?: string;
    periodEnd?: string;
  }) => {
    const search = new URLSearchParams({ report_type: params.reportType, recipient: params.recipient });
    if (params.date) search.set("date", params.date);
    if (params.periodStart) search.set("period_start", params.periodStart);
    if (params.periodEnd) search.set("period_end", params.periodEnd);
    return request<SalesReportRunResult>(`/api/v1/sales-reports/us-pod-call-report/send?${search}`, { method: "POST" });
  },
  getSyncSchedule: () =>
    request<SyncScheduleSettings>("/api/v1/settings/sync-schedule"),
  updateSyncSchedule: (data: Partial<SyncScheduleSettings>) =>
    request<SyncScheduleSettings>("/api/v1/settings/sync-schedule", {
      method: "PATCH",
      body: JSON.stringify(data),
    }),
  triggerTldvSync: () =>
    request<{ status: string }>("/api/v1/settings/sync-schedule/tldv-now", {
      method: "POST",
    }),
  stopTldvSync: () =>
    request<{ status: string; tldv_sync_enabled: boolean }>("/api/v1/settings/sync-schedule/tldv-stop", {
      method: "POST",
    }),
  getProspectVisibility: () =>
    request<{ user_ids: string[] }>("/api/v1/settings/prospect-visibility"),
  updateProspectVisibility: (userIds: string[]) =>
    request<{ user_ids: string[] }>("/api/v1/settings/prospect-visibility", {
      method: "PUT",
      body: JSON.stringify({ user_ids: userIds }),
    }),
  getSalesAnalyticsRoster: () =>
    request<{ user_ids: string[]; default_emails: string[] }>("/api/v1/settings/sales-analytics-roster"),
  updateSalesAnalyticsRoster: (userIds: string[]) =>
    request<{ user_ids: string[]; default_emails: string[] }>("/api/v1/settings/sales-analytics-roster", {
      method: "PATCH",
      body: JSON.stringify({ user_ids: userIds }),
    }),
  getZippySystemPrompt: () =>
    request<{ prompt: string; is_default: boolean }>("/api/v1/settings/zippy-system-prompt"),
  updateZippySystemPrompt: (prompt: string) =>
    request<{ prompt: string; is_default: boolean }>("/api/v1/settings/zippy-system-prompt", {
      method: "PATCH",
      body: JSON.stringify({ prompt }),
    }),
};

// ── Workspace insights (Sales Workspace / Dashboard) ────────────────────────

export type WorkspaceSummary = {
  open_deals: number;
  total_companies: number;
  total_contacts: number;
  scheduled_meetings: number;
  alerts_count: number;
};

export type WorkspaceAlert = {
  id: string;
  type: string;
  severity: "high" | "medium" | "low";
  title: string;
  description: string;
  entity_id?: string;
  entity_name?: string;
  entity_type?: string;
  link?: string;
  created_at: string;
};

export type WorkspaceInsightTone = "blue" | "green" | "amber" | "red";

export type WorkspaceInsightMetric = {
  key: string;
  label: string;
  value: string;
  hint: string;
  tone: WorkspaceInsightTone;
  link?: string;
};

export type WorkspaceInsightBucket = {
  key: string;
  label: string;
  count: number;
  amount?: number | null;
  tone: WorkspaceInsightTone;
};

export type WorkspaceInsightQueue = {
  key: string;
  label: string;
  count: number;
  hint: string;
  tone: WorkspaceInsightTone;
  link: string;
};

export type WorkspaceInsights = {
  generated_at: string;
  metrics: WorkspaceInsightMetric[];
  deal_stage_mix: WorkspaceInsightBucket[];
  deal_health_mix: WorkspaceInsightBucket[];
  prospect_stage_mix: WorkspaceInsightBucket[];
  meeting_readiness_mix: WorkspaceInsightBucket[];
  focus_queues: WorkspaceInsightQueue[];
  alerts: WorkspaceAlert[];
};

export type StageStatus = {
  stage: string;
  status: "ready" | "needs_action" | "blocked";
  count: number;
  blockers: string[];
  actions: string[];
};

export const workspaceApi = {
  summary: () =>
    request<WorkspaceSummary>("/api/v1/workspace/summary"),
  alerts: () =>
    request<WorkspaceAlert[]>("/api/v1/workspace/alerts"),
  insights: () =>
    request<WorkspaceInsights>("/api/v1/workspace/insights"),
  stageStatus: (stage: string) =>
    request<StageStatus>(`/api/v1/workspace/stages/${stage}`),
};
