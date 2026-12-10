export type RoleCode =
  | 'SUPER_ADMIN'
  | 'EXAM_TRUSTEE'
  | 'SETTER'
  | 'CENTRE_ADMIN'
  | 'INVIGILATOR'
  | 'STUDENT'
  | 'INVESTIGATOR';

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
    papers_referenced?: number;
    target_quota: number;
  };
  exam_contributions?: Array<{
    exam_id: number;
    exam_code: string;
    papers_referencing_questions: number;
  }>;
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
    assigned_papers?: number;
    open_incidents: number;
  };
  latest_paper?: {
    paper_id: number;
    paper_code: string;
    exam_id: number;
    job_id: number;
    bank_version: string;
    lifecycle_status: string;
    merkle_registry_id: number | null;
    merkle_leaf_hash: string | null;
    merkle_root: string | null;
    release_request_id: number | null;
    authorized_at: string | null;
    released_at: string | null;
  } | null;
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

export interface CentrePaperFeedItem {
  paper_id: number;
  paper_code: string;
  exam_id: number;
  exam_code: string;
  job_id: number;
  centre_id: number;
  centre_code: string;
  bank_version: string;
  lifecycle_status: string;
  creator_username: string;
  question_set_hash: string;
  merkle_registry_id: number | null;
  merkle_leaf_hash: string | null;
  merkle_root: string | null;
  merkle_verified: boolean;
  package_code: string | null;
  package_integrity_status: string | null;
  release_request_id: number | null;
  release_status: string | null;
  authorized_at: string | null;
  released_at: string | null;
  created_at: string;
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
  assigned_paper?: {
    paper_code: string;
    lifecycle_status: string;
    bank_version: string;
  } | null;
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

export type StudentExamState =
  | 'ASSIGNED'
  | 'AWAITING_AUTHORIZATION'
  | 'AUTHORIZED'
  | 'READY'
  | 'IN_PROGRESS'
  | 'SUBMITTED'
  | 'EXPIRED';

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
    scheduled_start: string;
    duration_minutes: number;
    exam_state: StudentExamState;
    submission_status: 'not_started' | 'in_progress' | 'submitted' | 'expired';
    can_start: boolean;
    exam_unlocked: boolean;
    availability_title: string;
    availability_message: string;
    remaining_seconds: number | null;
    started_at: string | null;
    expires_at: string | null;
    submitted_at: string | null;
    expired_at: string | null;
    server_time: string;
    answered_count: number | null;
    total_questions: number | null;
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
  exam_state: StudentExamState;
  started_at: string | null;
  expires_at: string | null;
  server_time: string;
  remaining_seconds: number;
  instructions: string;
  submission_status: 'not_started' | 'in_progress' | 'submitted' | 'expired';
  submitted_at: string | null;
  expired_at: string | null;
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
  watermark?: {
    token_code: string;
    payload_hex: string;
    tile_grid: number[][];
    issued_at: string;
  };
}

export interface StudentPublishedResultItem {
  assignment_id: number;
  exam_id: number;
  exam_code: string;
  exam_title: string;
  session_code: string;
  centre_code: string;
  paper_code?: string | null;
  submission_status: string;
  submitted_at: string | null;
  is_published: boolean;
  publication_status: 'unpublished' | 'published';
  availability_status: 'published' | 'pending_publication' | 'not_submitted';
  availability_message?: string;
  review_policy?: 'full_review' | 'scores_only';
  published_at?: string | null;
  marks_obtained?: number;
  maximum_marks?: number;
  percentage?: number;
  total_questions?: number;
  correct_count?: number;
  incorrect_count?: number;
  unanswered_count?: number;
  evaluation_status?: string;
}

export interface StudentPublishedResultDetail {
  assignment_id: number;
  exam_code: string;
  exam_title: string;
  session_code: string;
  centre_code: string;
  centre_name: string;
  paper_code: string | null;
  candidate_code: string;
  roll_number: string;
  student_name: string;
  seat_number: string;
  is_published: boolean;
  publication_status: 'published';
  review_policy: 'full_review' | 'scores_only';
  published_at: string | null;
  submitted_at: string | null;
  evaluated_at: string;
  evaluation_status: string;
  marks_obtained: number;
  maximum_marks: number;
  percentage: number;
  total_questions: number;
  correct_count: number;
  incorrect_count: number;
  unanswered_count: number;
  topic_breakdown: Array<{
    topic_id: number;
    topic_code: string;
    topic_name: string;
    total_questions: number;
    correct_count: number;
    incorrect_count: number;
    unanswered_count: number;
    marks_obtained: number;
    maximum_marks: number;
    percentage: number;
  }>;
  question_breakdown: Array<{
    position: number;
    question_id: number;
    question_code: string;
    topic_code: string;
    topic_name: string;
    difficulty: string;
    stem: string;
    option_a: string;
    option_b: string;
    option_c: string;
    option_d: string;
    selected_option: 'A' | 'B' | 'C' | 'D' | null;
    correct_option: 'A' | 'B' | 'C' | 'D';
    marks_possible: number;
    marks_awarded: number;
    status: 'correct' | 'incorrect' | 'unanswered';
  }>;
}

export interface InvigilatorSentinelAlert {
  incident_code: string;
  severity: 'high' | 'critical';
  status: string;
  affected_paper_id?: number | null;
  paper_code: string | null;
  paper_version: number | null;
  version_status?: string | null;
  containment_status?: string | null;
  operational_instructions?: string | null;
  replacement_status?: string | null;
  alert_message: string;
  last_seen_at: string;
}
