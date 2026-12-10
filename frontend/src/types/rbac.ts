export type RoleCode =
  | 'SUPER_ADMIN'
  | 'EXAM_TRUSTEE'
  | 'SETTER'
  | 'CENTRE_ADMIN'
  | 'INVIGILATOR'
  | 'STUDENT';

export interface AuthenticatedUser {
  id: number;
  username: string;
  email: string;
  full_name: string;
  role_code: RoleCode;
  role_name: string;
  portal_prefix: string;
  status: 'active' | 'suspended';
  is_active: boolean;
  mfa_enabled: boolean;
  must_reset_password: boolean;
  centre_id: number | null;
  centre_code: string | null;
  centre_name: string | null;
  setter_id: number | null;
  setter_code: string | null;
  trustee_id: number | null;
  trustee_code: string | null;
  permissions: string[];
  last_login_at?: string | null;
  created_at?: string;
  activity?: Array<{
    id: number;
    action: string;
    resource_type: string;
    outcome: string;
    created_at: string;
  }>;
}

export interface AuthSessionState {
  accessToken: string;
  expiresAt: string;
  user: AuthenticatedUser;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_at: string;
  portal_prefix: string;
  role_code: RoleCode;
  user: AuthenticatedUser;
}

export interface AdminUserRow {
  id: number;
  username: string;
  email: string;
  full_name: string;
  role_code: RoleCode;
  status: 'active' | 'suspended';
  is_active: boolean;
  mfa_enabled: boolean;
  must_reset_password: boolean;
  centre_id: number | null;
  centre_code: string | null;
  setter_id: number | null;
  setter_code: string | null;
  trustee_id: number | null;
  trustee_code: string | null;
  permissions: string[];
  last_login_at: string | null;
  created_at: string;
}

export interface SetterQuestionItem {
  id: number;
  code: string;
  topic_id: number;
  topic_code: string;
  topic_name: string;
  setter_id: number;
  stem: string;
  option_a: string;
  option_b: string;
  option_c: string;
  option_d: string;
  correct_option: 'A' | 'B' | 'C' | 'D';
  difficulty: 'easy' | 'medium' | 'hard';
  marks: number;
  status: 'active' | 'draft' | 'retired';
  usage_count: number;
  created_at: string;
  updated_at: string;
}

export interface SetterOverview {
  setter: {
    id: number;
    code: string;
    name: string;
    email: string;
    department: string;
    primary_topic_id: number | null;
  };
  totals: {
    total: number;
    active: number;
    draft: number;
    retired: number;
    easy: number;
    medium: number;
    hard: number;
    total_usage: number;
    target_quota: number;
  };
  topic_breakdown: Array<{
    topic_id: number;
    topic_code: string;
    topic_name: string;
    count: number;
  }>;
  notifications: Array<{ id: string; title: string; detail: string }>;
  recent_activity: Array<{
    id: number;
    action: string;
    resource_id: string | null;
    outcome: string;
    created_at: string;
  }>;
}

export interface CentreOverview {
  centre: {
    id: number;
    code: string;
    name: string;
    city: string;
    region: string;
    capacity: number;
    connectivity_mode: 'online' | 'offline';
    is_active: boolean;
  };
  metrics: {
    invigilators: number;
    students: number;
    devices: number;
    sessions: number;
    packages: number;
    packages_verified: number;
    open_incidents: number;
  };
  release_status: {
    latest_request_code: string | null;
    latest_request_status: string;
    offline_prestaged: boolean;
    offline_unlocked: boolean;
  };
  notifications: Array<{ id: string; title: string; detail: string }>;
  recent_activity: Array<{
    id: number;
    actor_username: string;
    action: string;
    outcome: string;
    created_at: string;
  }>;
}

export interface InvigilatorOverview {
  invigilator: {
    id: number;
    code: string;
    full_name: string;
    assigned_room: string;
    centre_code: string;
    centre_name: string;
  };
  metrics: {
    sessions: number;
    candidates: number;
    present: number;
    submitted: number;
    flagged: number;
    open_incidents: number;
  };
  notifications: Array<{ id: string; title: string; detail: string }>;
  recent_incidents: Array<{
    id: number;
    incident_code: string;
    severity: string;
    title: string;
    status: string;
    created_at: string;
  }>;
}

export interface StudentOverview {
  student: {
    id: number;
    candidate_code: string;
    roll_number: string;
    full_name: string;
    centre_code: string;
    centre_name: string;
  };
  assignment: {
    assignment_id: number;
    exam_code: string;
    exam_title: string;
    session_code: string;
    room_code: string;
    seat_number: string;
    duration_minutes: number;
    remaining_seconds: number;
    submission_status: 'not_started' | 'in_progress' | 'submitted';
    answered_count: number;
    total_questions: number;
    submitted_at: string | null;
  } | null;
  notifications: Array<{ id: string; title: string; detail: string }>;
  recent_activity: Array<{
    id: number;
    action: string;
    outcome: string;
    created_at: string;
  }>;
}

export interface StudentExamPayload {
  assignment_id: number;
  exam_code: string;
  exam_title: string;
  centre_code: string;
  room_code: string;
  seat_number: string;
  duration_minutes: number;
  remaining_seconds: number;
  instructions: string;
  submission_status: 'not_started' | 'in_progress' | 'submitted';
  submitted_at: string | null;
  responses: Record<string, 'A' | 'B' | 'C' | 'D'>;
  questions: Array<{
    position: number;
    stem: string;
    option_a: string;
    option_b: string;
    option_c: string;
    option_d: string;
    marks: number;
    selected_option?: 'A' | 'B' | 'C' | 'D';
  }>;
}
