import { API_ROOT } from '../lib/apiBase';
import type {
  AdminUserRow,
  AuthenticatedUser,
  AuthSessionState,
  CentreOverview,
  CentrePaperFeedItem,
  InvigilatorOverview,
  LoginResponse,
  SetterOverview,
  SetterQuestionItem,
  StudentExamPayload,
  StudentOverview,
  StudentPublishedResultDetail,
  StudentPublishedResultItem,
} from '../types/rbac';
import type {
  CentreSentinelStatusResponse,
  RegenerationJobDetail,
  RegenerationJobItem,
  SentinelEventListResponse,
  SmsReleaseCapsuleItem,
} from '../types/api';
import type { InvigilatorSentinelAlert } from '../types/rbac';

const AUTH_STORAGE_KEY = 'ghost_auth_session';

export function loadStoredAuthSession(): AuthSessionState | null {
  try {
    const raw = sessionStorage.getItem(AUTH_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as AuthSessionState;
    if (!parsed?.accessToken || !parsed?.user?.role_code) return null;
    return parsed;
  } catch {
    return null;
  }
}

export function saveStoredAuthSession(sess: AuthSessionState): void {
  sessionStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(sess));
}

export function clearStoredAuthSession(): void {
  sessionStorage.removeItem(AUTH_STORAGE_KEY);
}

export function getStoredAccessToken(): string | null {
  return loadStoredAuthSession()?.accessToken ?? null;
}

async function portalFetch<T>(
  path: string,
  init?: RequestInit & { token?: string | null },
): Promise<T> {
  const token = init?.token !== undefined ? init.token : getStoredAccessToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...((init?.headers as Record<string, string>) || {}),
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const res = await fetch(`${API_ROOT}${path}`, { ...init, headers });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) {
        detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
      }
    } catch {
      // ignore non-json error
    }
    if (res.status === 401 && path !== '/auth/login') {
      clearStoredAuthSession();
      window.dispatchEvent(new CustomEvent('ghostpaper:session-expired'));
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const authApi = {
  login: (identifier: string, password: string, totp_code?: string) =>
    portalFetch<LoginResponse>('/auth/login', {
      method: 'POST',
      token: null,
      body: JSON.stringify({ identifier, password, totp_code: totp_code || undefined }),
    }),

  logout: (token?: string) =>
    portalFetch<{ logged_out: boolean }>('/auth/logout', { method: 'POST', token }),

  me: (token?: string) => portalFetch<AuthenticatedUser>('/auth/me', { token }),

  changePassword: (current_password: string, new_password: string) =>
    portalFetch<{ password_updated: boolean }>('/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({ current_password, new_password }),
    }),

  requestPasswordReset: (identifier: string) =>
    portalFetch<{ accepted: boolean; message: string; dev_reset_token?: string | null }>(
      '/auth/reset-password/request',
      { method: 'POST', token: null, body: JSON.stringify({ identifier }) },
    ),

  confirmPasswordReset: (reset_token: string, new_password: string) =>
    portalFetch<{ reset_completed: boolean; username: string }>('/auth/reset-password/confirm', {
      method: 'POST',
      token: null,
      body: JSON.stringify({ reset_token, new_password }),
    }),

  setupMfa: () =>
    portalFetch<{ secret_b32: string; provisioning_uri: string; dev_sample_code?: string | null }>(
      '/auth/mfa/setup',
      { method: 'POST' },
    ),

  enableMfa: (totp_code: string) =>
    portalFetch<{ mfa_enabled: boolean }>('/auth/mfa/enable', {
      method: 'POST',
      body: JSON.stringify({ totp_code }),
    }),

  disableMfa: () =>
    portalFetch<{ mfa_enabled: boolean }>('/auth/mfa/disable', { method: 'POST' }),
};

export const adminRbacApi = {
  listUsers: (params?: { role_code?: string; status?: string; search?: string }) => {
    const q = new URLSearchParams();
    if (params?.role_code) q.set('role_code', params.role_code);
    if (params?.status) q.set('status', params.status);
    if (params?.search) q.set('search', params.search);
    const qs = q.toString();
    return portalFetch<AdminUserRow[]>(`/admin/users${qs ? `?${qs}` : ''}`);
  },
  createUser: (body: {
    username: string;
    email: string;
    full_name: string;
    password: string;
    role_code: string;
    centre_id?: number;
    trustee_id?: number;
    department?: string;
    mfa_enabled?: boolean;
  }) =>
    portalFetch<AdminUserRow>('/admin/users', { method: 'POST', body: JSON.stringify(body) }),
  suspendUser: (id: number) => portalFetch<AdminUserRow>(`/admin/users/${id}/suspend`, { method: 'POST' }),
  activateUser: (id: number) => portalFetch<AdminUserRow>(`/admin/users/${id}/activate`, { method: 'POST' }),
  resetUserPassword: (id: number) =>
    portalFetch<{ user_id: number; username: string; dev_reset_token?: string | null }>(
      `/admin/users/${id}/reset-password`,
      { method: 'POST' },
    ),
  setPermissionOverride: (id: number, permission_code: string, effect: 'allow' | 'deny' | 'inherit') =>
    portalFetch<AdminUserRow>(`/admin/users/${id}/permissions`, {
      method: 'PATCH',
      body: JSON.stringify({ permission_code, effect }),
    }),
  listRoles: () =>
    portalFetch<{
      roles: Array<{
        id: number;
        code: string;
        name: string;
        description: string;
        portal_prefix: string;
        permissions: string[];
      }>;
      permissions: Array<{ id: number; code: string; name: string; resource: string; action: string }>;
    }>('/admin/roles'),
  listSessions: () =>
    portalFetch<
      Array<{
        id: number;
        session_id_hex: string;
        username: string;
        role_code: string;
        mfa_verified: boolean;
        is_revoked: boolean;
        is_expired: boolean;
        ip_address: string | null;
        last_seen_at: string;
        expires_at: string;
      }>
    >('/admin/sessions'),
  revokeSession: (sessionId: number) =>
    portalFetch<{ revoked: boolean }>(`/admin/sessions/${sessionId}/revoke`, { method: 'POST' }),
  listAudit: (outcome?: string) =>
    portalFetch<
      Array<{
        id: number;
        actor_username: string;
        actor_role: string;
        action: string;
        resource_type: string;
        resource_id: string | null;
        outcome: string;
        created_at: string;
      }>
    >(`/admin/audit${outcome ? `?outcome=${encodeURIComponent(outcome)}` : ''}`),
  listIncidents: () =>
    portalFetch<
      Array<{
        id: number;
        incident_code: string;
        centre_code: string;
        severity: string;
        category: string;
        title: string;
        description: string;
        status: string;
        created_at: string;
      }>
    >('/admin/incidents'),
};

export const setterApi = {
  getOverview: () => portalFetch<SetterOverview>('/setter/overview'),
  listTopics: () =>
    portalFetch<Array<{ id: number; code: string; name: string; description: string | null }>>(
      '/setter/topics',
    ),
  listQuestions: (params?: { topic_id?: number; difficulty?: string; status?: string; search?: string }) => {
    const q = new URLSearchParams();
    if (params?.topic_id) q.set('topic_id', String(params.topic_id));
    if (params?.difficulty) q.set('difficulty', params.difficulty);
    if (params?.status) q.set('status', params.status);
    if (params?.search) q.set('search', params.search);
    const qs = q.toString();
    return portalFetch<{ items: SetterQuestionItem[]; total: number }>(
      `/setter/questions${qs ? `?${qs}` : ''}`,
    );
  },
  createQuestion: (body: {
    topic_id: number;
    stem: string;
    option_a: string;
    option_b: string;
    option_c: string;
    option_d: string;
    correct_option: 'A' | 'B' | 'C' | 'D';
    difficulty: 'easy' | 'medium' | 'hard';
    marks?: number;
    status?: 'active' | 'draft';
  }) =>
    portalFetch<SetterQuestionItem>('/setter/questions', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  updateQuestion: (id: number, body: Partial<SetterQuestionItem>) =>
    portalFetch<SetterQuestionItem>(`/setter/questions/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),
};

export interface CentreReadinessSession {
  id: number;
  session_code: string;
  title: string;
  room_code: string;
  status: string;
  scheduled_start: string;
  scheduled_end: string;
  paper_code: string | null;
  paper_lifecycle_status: string;
  candidates: number;
  present: number;
  submissions: Record<string, number>;
  open_incidents: number;
  checks: Record<string, boolean>;
  ready: boolean;
}

export interface CentreReadiness {
  centre_id: number;
  centre_code: string | null;
  registered_devices: number;
  active_sessions: CentreReadinessSession[];
  history: CentreReadinessSession[];
}

export const centreApi = {
  getReadiness: () => portalFetch<CentreReadiness>('/centre/readiness'),
  emergencyLockSession: (sessionId: number, reason: string) =>
    portalFetch<{ session_id: number; status: string }>(`/centre/sessions/${sessionId}/emergency-lock`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),
  getOverview: () => portalFetch<CentreOverview>('/centre/overview'),
  listPapers: () => portalFetch<CentrePaperFeedItem[]>('/centre/papers'),
  listInvigilators: () =>
    portalFetch<
      Array<{
        id: number;
        username: string;
        code: string;
        full_name: string;
        email: string;
        phone: string | null;
        assigned_room: string;
        is_active: boolean;
        user_status: string;
      }>
    >('/centre/invigilators'),
  createInvigilator: (body: {
    username: string;
    email: string;
    full_name: string;
    password: string;
    phone?: string;
    assigned_room?: string;
  }) => portalFetch('/centre/invigilators', { method: 'POST', body: JSON.stringify(body) }),
  toggleInvigilator: (id: number, action: 'activate' | 'suspend') =>
    portalFetch(`/centre/invigilators/${id}/${action}`, { method: 'POST' }),
  listStudents: () =>
    portalFetch<
      Array<{
        id: number;
        username: string;
        candidate_code: string;
        roll_number: string;
        full_name: string;
        email: string;
        is_active: boolean;
        user_status: string;
      }>
    >('/centre/students'),
  createStudent: (body: {
    username: string;
    email: string;
    full_name: string;
    password: string;
    candidate_code?: string;
    roll_number?: string;
  }) => portalFetch('/centre/students', { method: 'POST', body: JSON.stringify(body) }),
  listExams: () => portalFetch<Array<{ id: number; code: string; title: string }>>('/centre/exams'),
  listSessions: () =>
    portalFetch<
      Array<{
        id: number;
        session_code: string;
        exam_id: number;
        invigilator_name: string | null;
        title: string;
        room_code: string;
        duration_minutes: number;
        status: string;
        scheduled_start: string;
        scheduled_end: string;
        assigned_students: number;
      }>
    >('/centre/sessions'),
  createSession: (body: {
    exam_id: number;
    invigilator_id?: number;
    title: string;
    room_code: string;
    duration_minutes: number;
  }) => portalFetch('/centre/sessions', { method: 'POST', body: JSON.stringify(body) }),
  assignStudent: (sessionId: number, student_id: number, seat_number: string) =>
    portalFetch(`/centre/sessions/${sessionId}/assign`, {
      method: 'POST',
      body: JSON.stringify({ student_id, seat_number }),
    }),
  listDevices: () =>
    portalFetch<
      Array<{
        id: number;
        device_code: string;
        device_type: string;
        hostname: string;
        ip_address: string;
        status: string;
        last_heartbeat_at: string;
      }>
    >('/centre/devices'),
  createDevice: (body: { device_code: string; device_type: string; hostname: string; ip_address: string }) =>
    portalFetch('/centre/devices', { method: 'POST', body: JSON.stringify(body) }),
  listPackages: () =>
    portalFetch<
      Array<{
        id: number;
        package_code: string;
        package_version: number;
        encryption_status: string;
        signature_status: string;
        integrity_status: string;
        release_status: string;
        package_hash: string;
        last_verified_at: string | null;
      }>
    >('/centre/packages'),
  verifyPackage: (packageId: number) =>
    portalFetch<{ is_valid: boolean; package_code: string }>(`/centre/packages/${packageId}/verify`, {
      method: 'POST',
    }),
  getSyncStatus: () =>
    portalFetch<{
      centre_code: string;
      connectivity_mode: string;
      offline_prestaged: boolean;
      offline_unlocked: boolean;
      last_sync_event: string | null;
      last_sync_at: string | null;
    }>('/centre/sync'),
  triggerSync: () => portalFetch<{ synced_at: string; devices_refreshed: number }>('/centre/sync', { method: 'POST' }),
  listIncidents: () =>
    portalFetch<
      Array<{
        id: number;
        incident_code: string;
        severity: string;
        category: string;
        title: string;
        description: string;
        status: string;
        created_at: string;
      }>
    >('/centre/incidents'),
  updateIncident: (id: number, status: 'open' | 'acknowledged' | 'resolved') =>
    portalFetch(`/centre/incidents/${id}`, { method: 'PATCH', body: JSON.stringify({ status }) }),
  listAudit: () =>
    portalFetch<
      Array<{
        id: number;
        actor_username: string;
        actor_role: string;
        action: string;
        resource_type: string;
        outcome: string;
        created_at: string;
      }>
    >('/centre/audit'),
  getSentinelStatus: () =>
    portalFetch<CentreSentinelStatusResponse>('/centre/sentinel/status'),
  listSentinelEvents: (params?: { severity?: string; page?: number; page_size?: number }) => {
    const qs = new URLSearchParams();
    if (params?.severity && params.severity !== 'all') qs.set('severity', params.severity);
    if (params?.page) qs.set('page', String(params.page));
    if (params?.page_size) qs.set('page_size', String(params.page_size));
    const q = qs.toString();
    return portalFetch<SentinelEventListResponse>(`/centre/sentinel/events${q ? `?${q}` : ''}`);
  },
  listRegenerationJobs: () =>
    portalFetch<RegenerationJobItem[]>('/centre/sentinel/regeneration'),
  deliverRegenerationJob: (jobId: number) =>
    portalFetch<RegenerationJobDetail>(`/centre/sentinel/regeneration/${jobId}/deliver`, {
      method: 'POST',
    }),
  acknowledgeRegenerationJob: (
    jobId: number,
    body: {
      device_uid: string;
      observed_package_hash: string;
      nonce: string;
      ack_signature_b64: string;
    },
  ) =>
    portalFetch<RegenerationJobDetail>(`/centre/sentinel/regeneration/${jobId}/acknowledge`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  listCapsules: (examId?: number) =>
    portalFetch<{
      centre_id: number;
      centre_code: string;
      exam_id?: number;
      capsules: SmsReleaseCapsuleItem[];
    }>(`/centre/capsules${examId ? `?exam_id=${examId}` : ''}`),
  acknowledgeCapsule: (capsuleId: number, deviceUid?: string) =>
    portalFetch<SmsReleaseCapsuleItem>(`/centre/capsules/${capsuleId}/acknowledge`, {
      method: 'POST',
      body: JSON.stringify({ device_uid: deviceUid ?? null }),
    }),
  setDuressPin: (duressPin: string) =>
    portalFetch<{ configured: boolean; username: string }>('/centre/security/duress-pin', {
      method: 'POST',
      body: JSON.stringify({ duress_pin: duressPin }),
    }),
  listCosignSessions: () => portalFetch<any[]>('/centre/unlock-cosign/status'),
  initiateCosignUnlock: (body: {
    exam_id: number;
    paper_id: number;
    paper_version?: number;
    pin_or_password: string;
    ttl_seconds?: number;
  }) =>
    portalFetch<any>('/centre/unlock-cosign/initiate', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
};

export interface InvigilatorTimelineEvent {
  kind: 'audit' | 'incident';
  at: string | null;
  action: string;
  actor: string | null;
  actor_role: string;
  outcome: string;
  details: Record<string, unknown>;
}

export interface InvigilatorSubmissionSummary {
  session_id: number;
  session_status: string;
  total_candidates: number;
  present: number;
  by_submission_status: Record<string, number>;
}

export const invigilatorApi = {
  controlSession: (sessionId: number, action: 'start' | 'pause' | 'resume' | 'end', reason?: string) =>
    portalFetch<{ session_id: number; status: string; previous_status: string }>(
      `/invigilator/sessions/${sessionId}/control`,
      { method: 'POST', body: JSON.stringify({ action, reason: reason || null }) },
    ),
  getSubmissions: (sessionId: number) =>
    portalFetch<InvigilatorSubmissionSummary>(`/invigilator/sessions/${sessionId}/submissions`),
  getTimeline: (sessionId: number) =>
    portalFetch<InvigilatorTimelineEvent[]>(`/invigilator/sessions/${sessionId}/timeline`),
  getOverview: () => portalFetch<InvigilatorOverview>('/invigilator/overview'),
  listSessions: () =>
    portalFetch<
      Array<{
        id: number;
        session_code: string;
        title: string;
        room_code: string;
        status: string;
        duration_minutes: number;
        scheduled_start: string;
        scheduled_end: string;
        paper_code?: string | null;
        paper_lifecycle_status?: string;
        bank_version?: string | null;
      }>
    >('/invigilator/sessions'),
  listStudents: (sessionId?: number) =>
    portalFetch<
      Array<{
        assignment_id: number;
        session_id: number;
        session_code: string;
        student_id: number;
        candidate_code: string;
        roll_number: string;
        full_name: string;
        seat_number: string;
        attendance_status: 'pending' | 'present' | 'absent' | 'flagged';
        submission_status: string;
        answered_count: number;
      }>
    >(`/invigilator/students${sessionId ? `?session_id=${sessionId}` : ''}`),
  markAttendance: (assignmentId: number, attendance_status: 'pending' | 'present' | 'absent' | 'flagged') =>
    portalFetch(`/invigilator/assignments/${assignmentId}/attendance`, {
      method: 'PATCH',
      body: JSON.stringify({ attendance_status }),
    }),
  listIncidents: () =>
    portalFetch<
      Array<{
        id: number;
        incident_code: string;
        severity: string;
        category: string;
        title: string;
        description: string;
        status: string;
        created_at: string;
      }>
    >('/invigilator/incidents'),
  createIncident: (body: {
    session_id?: number;
    student_id?: number;
    severity: 'low' | 'medium' | 'high' | 'critical';
    category: string;
    title: string;
    description: string;
  }) => portalFetch('/invigilator/incidents', { method: 'POST', body: JSON.stringify(body) }),
  listSentinelAlerts: () => portalFetch<InvigilatorSentinelAlert[]>('/invigilator/sentinel/alerts'),
  listCosignSessions: () => portalFetch<any[]>('/invigilator/unlock-cosign/sessions'),
  approveCosignSession: (sessionCode: string, password: string) =>
    portalFetch<any>('/invigilator/unlock-cosign/approve', {
      method: 'POST',
      body: JSON.stringify({ session_code: sessionCode, password }),
    }),
};

export type LockdownEventType =
  | 'focus_lost'
  | 'minimized'
  | 'navigation_blocked'
  | 'close_attempt'
  | 'shortcut_blocked'
  | 'clipboard_blocked'
  | 'fullscreen_exit'
  | 'app_recovered';

export const studentApi = {
  reportSecurityEvent: (body: {
    event_type: LockdownEventType;
    detail?: string;
    client_time?: string;
    duration_ms?: number;
  }) =>
    portalFetch<{ recorded: boolean; incident_code?: string }>('/student/exam/security-event', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  authorizeExit: (body: { identifier: string; password: string; reason: string }) =>
    portalFetch<{ authorized: boolean; authorized_by: string; role: string }>('/student/exam/authorized-exit', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  getOverview: () => portalFetch<StudentOverview>('/student/overview'),
  startExam: () =>
    portalFetch<{
      assignment_id: number;
      exam_state: string;
      submission_status: string;
      started_at: string;
      expires_at: string;
      server_time: string;
      duration_minutes: number;
      remaining_seconds: number;
    }>('/student/exam/start', { method: 'POST' }),
  getExam: () => portalFetch<StudentExamPayload>('/student/exam'),
  saveAnswers: (responses: Record<string, 'A' | 'B' | 'C' | 'D'>, questionTimings?: Record<string, number>) =>
    portalFetch<{
      assignment_id: number;
      exam_state: string;
      submission_status: string;
      answered_count: number;
      remaining_seconds: number;
      server_time: string;
    }>('/student/exam/save', {
      method: 'POST',
      body: JSON.stringify({ responses, question_timings: questionTimings ?? {} }),
    }),
  submitExam: (responses: Record<string, 'A' | 'B' | 'C' | 'D'>, questionTimings?: Record<string, number>) =>
    portalFetch<{
      assignment_id: number;
      exam_state: string;
      submission_status: string;
      answered_count: number;
      submitted_at: string;
    }>('/student/exam/submit', {
      method: 'POST',
      body: JSON.stringify({ responses, question_timings: questionTimings ?? {} }),
    }),
  listResults: () =>
    portalFetch<{ items: StudentPublishedResultItem[] }>('/student/results'),
  getResultDetail: (assignmentId: number) =>
    portalFetch<StudentPublishedResultDetail>(`/student/results/${assignmentId}`),
};
