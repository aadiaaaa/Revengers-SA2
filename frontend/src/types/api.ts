export type DifficultyLevel = 'easy' | 'medium' | 'hard';
export type CorrectOption = 'A' | 'B' | 'C' | 'D';
export type QuestionStatus = 'active' | 'draft' | 'retired';
export type DatabaseHealthState =
  | 'online'
  | 'offline'
  | 'starting'
  | 'migration_required'
  | 'error';

export interface HealthStatus {
  status: string;
  db_state: DatabaseHealthState;
  database: string;
  postgres_version: string;
  alembic_revision?: string | null;
  alembic_head?: string | null;
  migrations_current: boolean;
  detail?: string | null;
}

export interface Topic {
  id: number;
  code: string;
  name: string;
  description: string | null;
  display_order: number;
  is_active: boolean;
  question_count: number;
  active_question_count: number;
  easy_count: number;
  medium_count: number;
  hard_count: number;
  total_usage: number;
  created_at: string;
  updated_at: string;
}

export interface Setter {
  id: number;
  code: string;
  name: string;
  email: string;
  department: string;
  primary_topic_id: number | null;
  primary_topic_name: string | null;
  is_active: boolean;
  question_count: number;
  active_question_count: number;
  total_usage: number;
  created_at: string;
  updated_at: string;
}

export interface Question {
  id: number;
  code: string;
  topic_id: number;
  setter_id: number;
  stem: string;
  option_a: string;
  option_b: string;
  option_c: string;
  option_d: string;
  correct_option: CorrectOption;
  difficulty: DifficultyLevel;
  marks: number;
  status: QuestionStatus;
  exposure_state?: QuestionExposureState;
  usage_count: number;
  content_hash: string;
  topic_code: string;
  topic_name: string;
  setter_code: string;
  setter_name: string;
  created_at: string;
  updated_at: string;
}

export interface QuestionListResponse {
  items: Question[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface BulkImportResult {
  inserted: number;
  skipped_duplicates: number;
  errors: string[];
}

export interface Exam {
  id: number;
  code: string;
  title: string;
  description: string | null;
  total_questions: number;
  questions_per_topic: number;
  max_per_setter: number;
  marks_per_question: number;
  total_marks: number;
  target_centres: number;
  target_easy: number;
  target_medium: number;
  target_hard: number;
  difficulty_tolerance: number;
  status: string;
  active_job_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface ValidationIssue {
  code: string;
  severity: 'error' | 'warning' | 'info';
  category: string;
  message: string;
  remediation?: string | null;
  details: Record<string, unknown>;
}

export interface BankValidationReport {
  exam_id: number;
  exam_code: string;
  is_valid: boolean;
  checked_at: string;
  summary: {
    active_topics: number;
    active_setters: number;
    active_centres: number;
    requested_papers: number;
    total_active_questions: number;
    eligible_questions: number;
    difficulty_supply: { easy: number; medium: number; hard: number };
    setter_effective_capacity: number;
    topics: Array<{
      topic_id: number;
      code: string;
      name: string;
      eligible_count: number;
      easy: number;
      medium: number;
      hard: number;
      distinct_setters: number;
    }>;
  };
  issues: ValidationIssue[];
}

export interface OverlapHistogramBin {
  shared_questions: number;
  pair_count: number;
}

export interface OverlapPairSummary {
  paper_a_code: string;
  centre_a_code: string;
  paper_b_code: string;
  centre_b_code: string;
  shared_questions: number;
  overlap_pct: number;
}

export interface UsageHistogramBin {
  usage_count: number;
  question_count: number;
}

export interface GenerationJob {
  id: number;
  exam_id: number;
  exam_code: string;
  exam_title: string;
  status: 'pending' | 'running' | 'completed' | 'failed';
  seed: number;
  requested_papers: number;
  generated_papers: number;
  progress_pct: number;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
  validation_summary: {
    all_papers_valid?: boolean;
    valid_papers?: number;
    invalid_papers?: number;
    unique_hashes?: number;
    centres_assigned?: number;
    hard_constraints?: Record<string, unknown>;
  };
  overlap_metrics: {
    total_pairs?: number;
    min_overlap?: number;
    max_overlap?: number;
    mean_overlap?: number;
    median_overlap?: number;
    p95_overlap?: number;
    std_overlap?: number;
    mean_overlap_pct?: number;
    max_overlap_pct?: number;
    histogram?: OverlapHistogramBin[];
    top_pairs?: OverlapPairSummary[];
  };
  usage_metrics: {
    eligible_pool_size?: number;
    total_question_slots?: number;
    min_usage?: number;
    max_usage?: number;
    mean_usage?: number;
    std_usage?: number;
    unused_count?: number;
    usage_spread?: number;
    histogram?: UsageHistogramBin[];
    topic_balance?: Array<{
      topic_code: string;
      topic_name: string;
      pool_size: number;
      min_usage: number;
      max_usage: number;
      mean_usage: number;
    }>;
  };
  error_message: string | null;
  propagation_status?: 'pending' | 'processing' | 'completed' | 'failed' | null;
  propagation_error?: string | null;
  merkle_registry_id?: number | null;
  merkle_root?: string | null;
  release_request_id?: number | null;
  created_at: string;
}

export type PaperLifecycleStatus =
  | 'GENERATED'
  | 'MERKLE_REGISTERED'
  | 'AWAITING_AUTHORIZATION'
  | 'AUTHORIZED'
  | 'RELEASED';

export interface PaperSummary {
  id: number;
  exam_id: number;
  job_id: number;
  centre_id: number;
  centre_code: string;
  centre_name: string;
  centre_city: string;
  centre_region: string;
  paper_code: string;
  question_set_hash: string;
  total_questions: number;
  total_marks: number;
  easy_count: number;
  medium_count: number;
  hard_count: number;
  max_setter_count: number;
  distinct_setters: number;
  max_overlap_with_other: number;
  mean_overlap_with_other: number;
  is_valid: boolean;
  bank_version?: string;
  lifecycle_status?: PaperLifecycleStatus;
  creator_username?: string;
  merkle_registry_id?: number | null;
  merkle_leaf_hash?: string | null;
  merkle_root?: string | null;
  merkle_registered_at?: string | null;
  release_request_id?: number | null;
  authorized_at?: string | null;
  released_at?: string | null;
  created_at: string;
}

export interface PaperListResponse {
  items: PaperSummary[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface PaperQuestionItem {
  position: number;
  marks: number;
  question_id: number;
  question_code: string;
  topic_id: number;
  topic_code: string;
  topic_name: string;
  setter_id: number;
  setter_code: string;
  setter_name: string;
  difficulty: DifficultyLevel;
  stem: string;
  option_a: string;
  option_b: string;
  option_c: string;
  option_d: string;
  correct_option: CorrectOption;
  global_usage_count: number;
}

export interface OverlapNeighbor {
  paper_id: number;
  paper_code: string;
  centre_code: string;
  centre_name: string;
  shared_questions: number;
  overlap_pct: number;
}

export interface PaperDetail extends PaperSummary {
  validation_details: {
    checks?: Record<string, boolean>;
    difficulty_counts?: { easy: number; medium: number; hard: number };
    difficulty_targets?: { easy: number; medium: number; hard: number; tolerance: number };
  };
  topic_breakdown: Array<{
    topic_id: number;
    topic_code: string;
    topic_name: string;
    count: number;
    marks: number;
    easy: number;
    medium: number;
    hard: number;
  }>;
  setter_breakdown: Array<{
    setter_id: number;
    setter_code: string;
    setter_name: string;
    department: string;
    count: number;
    marks: number;
  }>;
  questions: PaperQuestionItem[];
  nearest_neighbors: OverlapNeighbor[];
}

export interface DashboardOverview {
  bank_totals: {
    total_questions: number;
    active_questions: number;
    active_topics: number;
    active_setters: number;
    active_centres: number;
    exams: number;
    generation_jobs: number;
    active_papers: number;
  };
  difficulty_distribution: { easy: number; medium: number; hard: number };
  topic_stats: Array<{
    id: number;
    code: string;
    name: string;
    active_questions: number;
    easy: number;
    medium: number;
    hard: number;
    total_usage: number;
  }>;
  setter_stats: Array<{
    id: number;
    code: string;
    name: string;
    department: string;
    active_questions: number;
    total_usage: number;
  }>;
  active_exam: Exam | null;
  latest_job: GenerationJob | null;
  validation_snapshot: BankValidationReport | null;
}

// --- Feature 2: Cryptographic Protection & Encrypted Packages ---
export interface CryptoStatus {
  provider_metadata: {
    provider_type: string;
    is_hardware_kms: boolean;
    kdf_algorithm: string;
    encryption_algorithm: string;
    signature_algorithm: string;
    active_signing_key_id: string;
    note: string;
  };
  active_exam_id: number | null;
  active_exam_code: string | null;
  active_job_id: number | null;
  total_papers: number;
  encrypted_count: number;
  not_generated_count: number;
  signature_verified_count: number;
  integrity_verified_count: number;
  verification_failed_count: number;
  locked_count: number;
}

export interface PublicVerificationKey {
  signing_key_id: string;
  signature_algorithm: string;
  public_key_pem: string;
}

export interface CentrePackageRow {
  paper_id: number;
  paper_code: string;
  job_id: number;
  exam_id: number;
  exam_code: string;
  centre_id: number;
  centre_code: string;
  centre_name: string;
  centre_city: string;
  centre_region: string;
  package_id: number | null;
  package_code: string | null;
  package_version: number | null;
  manifest_version: string | null;
  algorithm: string | null;
  kdf_algorithm: string | null;
  signature_algorithm: string | null;
  signing_key_id: string | null;
  encryption_status: 'not_generated' | 'encrypted' | 'failed';
  signature_status: 'not_generated' | 'verified' | 'invalid' | 'unverified';
  integrity_status: 'not_generated' | 'verified' | 'failed' | 'unverified';
  release_status: 'not_generated' | 'locked';
  last_verified_at: string | null;
  created_at: string | null;
}

export interface CentrePackageListResponse {
  items: CentrePackageRow[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface PackageAuditLogEntry {
  id: number;
  event_type: string;
  outcome: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface EncryptedPackageDetail {
  id: number;
  paper_id: number;
  paper_code: string;
  exam_id: number;
  exam_code: string;
  centre_id: number;
  centre_code: string;
  centre_name: string;
  centre_city: string;
  centre_region: string;
  package_code: string;
  package_version: number;
  manifest_version: string;
  algorithm: string;
  kdf_algorithm: string;
  signature_algorithm: string;
  signing_key_id: string;
  question_set_hash: string;
  encrypted_questions_hash: string;
  encrypted_answer_key_hash: string;
  package_hash: string;
  questions_nonce_b64: string;
  answer_key_nonce_b64: string;
  manifest_json: Record<string, unknown>;
  manifest_signature_b64: string;
  encryption_status: string;
  signature_status: string;
  integrity_status: string;
  release_status: string;
  last_verified_at: string | null;
  created_at: string;
  audit_logs: PackageAuditLogEntry[];
}

export interface BulkGeneratePackagesResult {
  job_id: number;
  total_papers: number;
  created_count: number;
  reused_count: number;
  duration_ms: number;
}

export interface PackageVerificationResult {
  package_id: number;
  package_code: string;
  is_valid: boolean;
  signature_valid: boolean;
  metadata_bound_valid: boolean;
  questions_hash_valid: boolean;
  answer_key_hash_valid: boolean;
  package_hash_valid: boolean;
  failure_reasons: string[];
  signature_status: string;
  integrity_status: string;
  release_status: string;
  last_verified_at: string | null;
}

export interface BulkVerifyPackagesResult {
  job_id: number;
  total_verified_checked: number;
  verified_count: number;
  failed_count: number;
  failed_packages: Array<{ package_code: string; reasons: string[] }>;
  duration_ms: number;
}

// --- Feature 3: Merkle Tree Assignment Registry & Tamper-Evident Proofs ---
export interface RegistryCommitment {
  id: number;
  registry_id: number;
  signing_key_id: string;
  signature_algorithm: string;
  signature_b64: string;
  canonical_commitment: Record<string, unknown>;
  commitment_hash: string;
  archive_ref: string;
  verification_status: 'verified' | 'invalid' | 'tampered';
  last_verified_at: string | null;
  created_at: string;
}

export interface AssignmentRegistry {
  id: number;
  registry_code: string;
  exam_id: number;
  exam_code: string;
  job_id: number;
  registry_version: number;
  merkle_root: string;
  leaf_count: number;
  status: 'committed' | 'superseded';
  previous_registry_id: number | null;
  correction_reason: string | null;
  initiated_by: string;
  created_at: string;
  commitment: RegistryCommitment | null;
}

export interface RegistryLeaf {
  id: number;
  registry_id: number;
  leaf_index: number;
  centre_id: number;
  centre_code: string;
  centre_name: string;
  paper_id: number;
  package_id: number;
  package_version: number;
  question_set_hash: string;
  encrypted_package_hash: string;
  canonical_record: Record<string, unknown>;
  leaf_hash: string;
}

export interface RegistryLeafListResponse {
  items: RegistryLeaf[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface MerkleProofSibling {
  position: 'left' | 'right';
  hash: string;
}

export interface AssignmentInclusionProof {
  registry_id: number;
  registry_code: string;
  registry_version: number;
  centre_code: string;
  centre_name: string;
  leaf_index: number;
  leaf_hash: string;
  merkle_root: string;
  siblings: MerkleProofSibling[];
  assignment_record: Record<string, unknown>;
  signing_key_id: string | null;
  root_signature_b64: string | null;
}

export interface VerifyInclusionProofResult {
  is_valid: boolean;
  leaf_hash_valid: boolean;
  commitment_signature_valid: boolean | null;
  reconstructed_root: string;
  expected_root: string;
  failure_reason: string | null;
}

export interface RegistryIntegrityReport {
  registry_id: number;
  registry_code: string;
  exam_id: number;
  registry_version: number;
  is_valid: boolean;
  commitment_signature_valid: boolean;
  archive_matches_db: boolean;
  merkle_tree_reconstructed_valid: boolean;
  live_assignments_match: boolean;
  trusted_merkle_root: string;
  reconstructed_merkle_root: string;
  leaf_count: number;
  mismatches: Array<Record<string, unknown>>;
  failure_reasons: string[];
  verified_at: string;
}

export interface ExportedCommitmentBundle {
  archive_ref: string;
  registry_code: string;
  commitment: Record<string, unknown>;
  commitment_hash: string;
  signature_b64: string;
  signing_key_id: string;
}

// --- Feature 4: Trustee Release Authorization & Offline Centre Unlocking ---
export interface Trustee {
  id: number;
  code: string;
  name: string;
  role: string;
  email: string;
  key_id: string;
  public_key_pem: string;
  status: 'active' | 'revoked';
  revoked_at: string | null;
  created_at: string;
}

export interface TrusteeApproval {
  id: number;
  release_request_id: number;
  trustee_id: number;
  trustee_code: string;
  trustee_name: string;
  trustee_role: string;
  key_id: string;
  approval_nonce: string;
  payload_hash: string;
  signature_verified: boolean;
  approved_at: string;
}

export interface ReleaseCertificate {
  id: number;
  release_request_id: number;
  certificate_code: string;
  exam_id: number;
  registry_id: number;
  registry_version: number;
  merkle_root: string;
  approval_count: number;
  trustee_approval_ids: number[];
  certificate_hash: string;
  authority_key_id: string;
  authority_signature_b64: string;
  created_at: string;
}

export interface ReleaseRequest {
  id: number;
  request_code: string;
  exam_id: number;
  exam_code: string;
  registry_id: number;
  registry_version: number;
  merkle_root: string;
  release_scope: 'all_centres' | 'online_only' | 'offline_only' | 'single_centre';
  target_centre_id: number | null;
  quorum_required: number;
  approval_count: number;
  window_start: string;
  window_end: string;
  expires_at: string;
  status: 'pending' | 'authorized' | 'expired' | 'revoked';
  initiated_by: string;
  revoked_reason: string | null;
  created_at: string;
  approvals: TrusteeApproval[];
  certificate: ReleaseCertificate | null;
}

export interface ReleaseToken {
  id: number;
  release_request_id: number;
  centre_id: number;
  centre_code: string;
  centre_name: string;
  connectivity_mode: 'online' | 'offline';
  package_id: number;
  token_byte_length: number;
  token_sha256: string;
  token_b64: string;
  issuer_key_id: string;
  window_start: string;
  expires_at: string;
  status: 'issued' | 'consumed' | 'revoked';
  created_at: string;
}

export interface CentreReleaseDashboardRow {
  centre_id: number;
  centre_code: string;
  centre_name: string;
  city: string;
  region: string;
  connectivity_mode: 'online' | 'offline';
  key_provisioned: boolean;
  envelope_ready: boolean;
  prestaged_offline: boolean;
  token_issued: boolean;
  token_byte_length: number | null;
  token_status: string | null;
  unlocked: boolean;
  last_event: string | null;
  last_event_outcome: string | null;
}

export interface CentreReleaseDashboardResponse {
  summary: {
    total_centres: number;
    online_centres: number;
    offline_centres: number;
    envelopes_ready: number;
    offline_prestaged: number;
    tokens_issued: number;
    unlocked_centres: number;
  };
  items: CentreReleaseDashboardRow[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ReleaseEvent {
  id: number;
  exam_id: number | null;
  centre_id: number | null;
  release_request_id: number | null;
  package_id: number | null;
  event_type: string;
  mode: string;
  outcome: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface PaperLifecycleSummary {
  exam_id: number;
  exam_code: string;
  active_job_id: number | null;
  total_papers: number;
  lifecycle_counts: Record<string, number>;
  merkle_registered_count: number;
  awaiting_authorization_count: number;
  authorized_count: number;
  released_count: number;
  latest_registry_id: number | null;
  latest_registry_version: number | null;
  latest_merkle_root: string | null;
  latest_release_request_id: number | null;
  latest_release_status: string | null;
  outbox_status: string | null;
  outbox_error: string | null;
}

// --- Examination Results & Performance Reports (Super Admin) ---
export type ResultEvaluationStatus = 'not_submitted' | 'pending' | 'evaluated' | 're_evaluated';
export type ResultPublicationStatus = 'unpublished' | 'published';
export type ResultReviewPolicy = 'full_review' | 'scores_only';

export interface ResultsExamSummary {
  id: number;
  code: string;
  title: string;
  total_questions: number;
  total_marks: number;
  status: string;
}

export interface ResultsOverviewData {
  exam_id: number;
  exam_code: string;
  exam_title: string;
  total_questions: number;
  maximum_marks: number;
  registered_students: number;
  submitted_count: number;
  evaluated_count: number;
  pending_evaluation_count: number;
  not_submitted_count: number;
  average_marks: number | null;
  average_percentage: number | null;
  highest_marks: number | null;
  lowest_marks: number | null;
  grading_configured: boolean;
  pass_count: number | null;
  fail_count: number | null;
  publication_status: ResultPublicationStatus;
  review_policy: ResultReviewPolicy;
  published_by_username: string | null;
  published_at: string | null;
  last_correction_at: string | null;
  last_correction_reason: string | null;
}

export interface ResultsOverviewResponse {
  exams: ResultsExamSummary[];
  overview: ResultsOverviewData | null;
}

export interface AdminStudentResultRow {
  assignment_id: number;
  result_id: number | null;
  student_id: number;
  candidate_code: string;
  roll_number: string;
  student_name: string;
  centre_code: string;
  exam_id: number;
  exam_code: string;
  exam_title: string;
  session_code: string;
  paper_id: number | null;
  paper_code: string | null;
  submission_status: string;
  marks_obtained: number | null;
  maximum_marks: number;
  percentage: number | null;
  correct_count: number | null;
  incorrect_count: number | null;
  unanswered_count: number | null;
  evaluation_status: ResultEvaluationStatus;
  publication_status: ResultPublicationStatus;
  submitted_at: string | null;
  evaluated_at: string | null;
}

export interface AdminStudentResultsResponse {
  items: AdminStudentResultRow[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface TopicPerformanceItem {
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
}

export interface QuestionResultBreakdownItem {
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
}

export interface AdminStudentReportDetail {
  assignment_id: number;
  result_id: number | null;
  student: {
    id: number;
    candidate_code: string;
    roll_number: string;
    full_name: string;
    email: string;
    centre_code: string;
    centre_name: string;
    seat_number: string;
  };
  exam: {
    id: number;
    code: string;
    title: string;
    session_code: string;
    room_code: string;
    paper_id: number | null;
    paper_code: string | null;
    total_questions: number;
    maximum_marks: number;
  };
  evaluation_status: ResultEvaluationStatus;
  publication_status: ResultPublicationStatus;
  review_policy: ResultReviewPolicy;
  submission_status: string;
  started_at: string | null;
  submitted_at: string | null;
  evaluated_at: string | null;
  evaluated_by_username: string | null;
  corrected_at: string | null;
  corrected_by_username: string | null;
  correction_note: string | null;
  published_at: string | null;
  published_by_username: string | null;
  marks_obtained: number | null;
  maximum_marks: number;
  percentage: number | null;
  correct_count: number | null;
  incorrect_count: number | null;
  unanswered_count: number | null;
  topic_breakdown: TopicPerformanceItem[];
  question_breakdown: QuestionResultBreakdownItem[];
}

export interface EvaluateResultsResponse {
  exam_id: number;
  exam_code: string;
  evaluated_now: number;
  skipped_existing: number;
  publication_status: ResultPublicationStatus;
}

export interface PublishResultsResponse {
  exam_id: number;
  exam_code: string;
  publication_status: ResultPublicationStatus;
  review_policy: ResultReviewPolicy;
  published_by_username: string;
  published_at: string | null;
  evaluated_count: number;
}

export interface CorrectResultsResponse {
  exam_id: number;
  exam_code: string;
  re_evaluated_count: number;
  review_policy: ResultReviewPolicy;
  reason: string;
  corrected_by_username: string;
  corrected_at: string | null;
}

// --- VAYRON SENTINEL Phase 1 (Super Admin Security Monitoring) ---
export type SentinelDeviceHealth = 'healthy' | 'degraded' | 'offline' | 'tampered' | 'flagged';
export type SentinelSeverity = 'info' | 'low' | 'medium' | 'high' | 'critical';
export type SentinelIncidentStatus = 'open' | 'investigating' | 'contained' | 'resolved' | 'false_positive';
export type SentinelEscalationLabel =
  | 'warning_1'
  | 'warning_2'
  | 'critical_escalation'
  | 'confirmed_compromise';

export interface SentinelOverview {
  total_devices: number;
  healthy_agents: number;
  offline_agents: number;
  flagged_devices: number;
  total_events: number;
  warning_events: number;
  critical_incidents: number;
  active_incidents: number;
  centres_flagged: number;
  escalation_policy: {
    warning_window_minutes: number;
    attempt_threshold: number;
    dedup_window_seconds: number;
    offline_heartbeat_timeout_seconds: number;
  };
}

export interface SentinelDevice {
  id: number;
  device_uid: string;
  centre_id: number;
  centre_code: string | null;
  centre_name: string | null;
  connectivity_mode: string | null;
  device_code: string;
  hostname: string;
  os_platform: string;
  agent_version: string;
  service_identity: string;
  key_fingerprint: string;
  registration_status: 'active' | 'suspended' | 'revoked';
  health_status: SentinelDeviceHealth;
  persisted_health_status: SentinelDeviceHealth;
  flagged_for_investigation: boolean;
  flag_reason: string | null;
  quarantined?: boolean;
  quarantine_reason?: string | null;
  last_heartbeat_at: string | null;
  last_sync_at: string | null;
  last_event_hash: string | null;
  last_sequence_number: number;
  buffered_backlog_count: number;
  audit_capability: Record<string, unknown>;
  created_at: string;
}

export interface SentinelEventItem {
  id: number;
  event_id: string;
  centre_id: number;
  centre_code: string | null;
  centre_name: string | null;
  device_id: number;
  device_uid: string | null;
  device_code: string | null;
  incident_id: number | null;
  paper_id: number | null;
  paper_code: string | null;
  paper_version: number | null;
  exam_id: number | null;
  sequence_number: number;
  event_type: string;
  timestamp: string;
  received_at: string;
  severity: SentinelSeverity;
  classification: 'suspicious' | 'confirmed_compromise' | 'benign_system' | 'operational';
  escalation_stage: 'none' | SentinelEscalationLabel;
  actor_identity: string;
  process_identity: string;
  file_path_redacted: string | null;
  description: string;
  metadata: Record<string, unknown>;
  evidence_hash: string;
  previous_event_hash: string;
  chain_verified: boolean;
  synchronization_status: 'synced' | 'buffered_reconciled' | 'verified';
  sync_batch_id: string | null;
}

export interface SentinelEventListResponse {
  items: SentinelEventItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface SentinelIncident {
  id: number;
  incident_uid: string;
  incident_code: string;
  centre_id: number;
  centre_code: string | null;
  centre_name: string | null;
  device_id: number | null;
  device_uid: string | null;
  device_code: string | null;
  paper_id: number | null;
  paper_code: string | null;
  paper_version: number | null;
  exam_id: number | null;
  title: string;
  summary: string;
  category: string;
  severity: 'low' | 'medium' | 'high' | 'critical';
  escalation_level: number;
  escalation_label: SentinelEscalationLabel;
  status: SentinelIncidentStatus;
  event_count: number;
  flagged_centre: boolean;
  confirmed_compromise: boolean;
  investigation_notes: string | null;
  first_seen_at: string;
  last_seen_at: string;
  escalated_at: string | null;
  resolved_at: string | null;
  created_at: string;
}

export interface SentinelIncidentAction {
  id: number;
  actor_username: string;
  action_type: string;
  from_status: string | null;
  to_status: string | null;
  note: string;
  created_at: string;
}

export interface SentinelIncidentDetail {
  incident: SentinelIncident;
  device: SentinelDevice | null;
  events: SentinelEventItem[];
  actions: SentinelIncidentAction[];
}

export interface CentreSentinelStatusResponse {
  centre_id: number;
  centre_code: string;
  centre_name: string;
  connectivity_mode: string;
  agent_status: 'unregistered' | SentinelDeviceHealth;
  registered_agents: number;
  last_heartbeat_at: string | null;
  last_sync_at: string | null;
  last_sync_status: string | null;
  warnings_count: number;
  critical_alerts_count: number;
  centre_quarantined?: boolean;
  centre_quarantine_reason?: string | null;
  quarantined_devices_count?: number;
  lockdown_notifications?: LockdownCentreNotification[];
  devices: SentinelDevice[];
  incidents: SentinelIncident[];
  recent_events: SentinelEventItem[];
}

// --- VAYRON LOCKDOWN Phase 2 ---
export type PaperVersionStatus =
  | 'prepared'
  | 'encrypted'
  | 'released'
  | 'active'
  | 'flagged'
  | 'revoked'
  | 'superseded';

export type ContainmentRequestStatus = 'pending_approval' | 'approved' | 'rejected' | 'executed';

export interface LockdownOverview {
  pending_containment_requests: number;
  flagged_versions: number;
  revoked_versions: number;
  superseded_versions: number;
  quarantined_devices: number;
  quarantined_centres: number;
}

export interface PaperVersionItem {
  id: number;
  paper_id: number;
  paper_code: string | null;
  exam_id: number;
  exam_code: string | null;
  centre_id: number;
  centre_code: string | null;
  centre_name: string | null;
  package_id: number | null;
  version_number: number;
  version_code: string;
  status: PaperVersionStatus;
  is_current: boolean;
  forensic_package_hash: string | null;
  prepared_at: string;
  encrypted_at: string | null;
  released_at: string | null;
  activated_at: string | null;
  flagged_at: string | null;
  revoked_at: string | null;
  superseded_at: string | null;
  revocation_reason: string | null;
  revoked_by_username: string | null;
}

export interface PaperVersionListResponse {
  items: PaperVersionItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ContainmentRequestItem {
  id: number;
  request_uid: string;
  request_code: string;
  incident_id: number | null;
  incident_code: string | null;
  centre_id: number;
  centre_code: string | null;
  centre_name: string | null;
  device_id: number | null;
  device_code: string | null;
  exam_id: number | null;
  paper_id: number;
  paper_code: string | null;
  paper_version_id: number;
  version_code: string | null;
  paper_version: number;
  version_status: PaperVersionStatus | null;
  trigger_classification: string;
  status: ContainmentRequestStatus;
  reason: string;
  evidence_event_ids: string[];
  evidence_hashes: string[];
  quarantine_device_requested: boolean;
  quarantine_centre_requested: boolean;
  initiated_by_username: string;
  approved_by_username: string | null;
  approval_note: string | null;
  approved_at: string | null;
  rejected_by_username: string | null;
  rejected_at: string | null;
  rejection_reason: string | null;
  created_at: string;
}

export interface ContainmentActionItem {
  id: number;
  actor_username: string;
  action_type: string;
  note: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface ContainmentRequestDetail {
  request: ContainmentRequestItem;
  actions: ContainmentActionItem[];
}

export interface QuarantineRecordItem {
  id: number;
  quarantine_code: string;
  scope: 'device' | 'centre' | 'paper_version';
  status: 'active' | 'released';
  centre_id: number;
  centre_code: string | null;
  centre_name: string | null;
  device_id: number | null;
  device_code: string | null;
  paper_version_id: number | null;
  version_code: string | null;
  containment_request_id: number | null;
  reason: string;
  quarantined_by_username: string;
  quarantined_at: string;
  released_by_username: string | null;
  release_reason: string | null;
  released_at: string | null;
}

export interface LockdownCentreNotification {
  request_code: string;
  affected_paper_id: number;
  paper_code: string | null;
  paper_version: number;
  version_status: PaperVersionStatus;
  incident_code: string | null;
  containment_status: string;
  operational_instructions: string;
  replacement_status: string;
  replacement_job_id?: number | null;
  replacement_job_code?: string | null;
  replacement_overall_status?: string | null;
  replacement_version?: number | null;
  updated_at: string;
}

// --- VAYRON REGENERATION Phase 3 (Replacement Papers, Distribution & Activation) ---
export type RegenerationOverallStatus =
  | 'pending_generation'
  | 'generated'
  | 'awaiting_approval'
  | 'approved'
  | 'distribution_pending'
  | 'delivered'
  | 'verification_pending'
  | 'verified'
  | 'ready_for_activation'
  | 'active'
  | 'failed';

export interface RegenerationOverview {
  total_jobs: number;
  active_jobs: number;
  generated_replacements: number;
  awaiting_approval: number;
  awaiting_delivery: number;
  awaiting_verification: number;
  ready_for_activation: number;
  activated_replacements: number;
  failed_jobs: number;
}

export interface RegenerationJobItem {
  id: number;
  job_uid: string;
  job_code: string;
  exam_id: number;
  exam_code: string | null;
  centre_id: number;
  centre_code: string | null;
  centre_name: string | null;
  connectivity_mode: string | null;
  incident_id: number | null;
  incident_code: string | null;
  containment_request_id: number | null;
  original_paper_id: number;
  paper_code: string | null;
  original_version_id: number;
  original_version_code: string | null;
  original_version_number: number;
  original_version_status: PaperVersionStatus | null;
  replacement_version_id: number | null;
  replacement_version_code: string | null;
  replacement_version_number: number | null;
  replacement_version_status: PaperVersionStatus | null;
  replacement_package_id: number | null;
  replacement_package_code: string | null;
  replacement_package_hash: string | null;
  replacement_registry_id: number | null;
  replacement_release_request_id: number | null;
  release_request_code: string | null;
  release_request_status: string | null;
  trustee_approvals_count: number;
  trustee_quorum_required: number;
  overall_status: RegenerationOverallStatus;
  generation_status: string;
  approval_status: string;
  delivery_status: string;
  verification_status: string;
  activation_status: string;
  is_offline_centre: boolean;
  offline_contingency_required: boolean;
  offline_contingency_note: string | null;
  overlap_with_compromised_count: number;
  constraints_summary: Record<string, unknown>;
  approved_package_hash: string | null;
  approved_merkle_root: string | null;
  trustee_approved_at: string | null;
  delivered_at: string | null;
  verified_at: string | null;
  activated_at: string | null;
  failed_at: string | null;
  failure_reason: string | null;
  retry_count: number;
  initiated_by_username: string;
  activated_by_username: string | null;
  ack_payload: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface RegenerationAuditEventItem {
  id: number;
  actor_username: string;
  actor_role: string;
  event_type: string;
  from_status: string | null;
  to_status: string | null;
  note: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface RegenerationJobDetail {
  job: RegenerationJobItem;
  audit_timeline: RegenerationAuditEventItem[];
}

// --- VAYRON FORENSICS Phase 4 (Investigation, Custody, Timeline, Correlation, Attribution & Reporting) ---
export type ForensicCaseStatus = 'open' | 'under_investigation' | 'awaiting_review' | 'closed';
export type ForensicConfidenceLevel = 'insufficient_evidence' | 'low' | 'moderate' | 'high';
export type ForensicIntegrityStatus = 'verified' | 'unverified' | 'compromised';

export interface ForensicsOverview {
  total_cases: number;
  open_cases: number;
  under_investigation: number;
  awaiting_review: number;
  closed_cases: number;
  integrity_warning_cases: number;
  investigators: Array<{
    id: number;
    username: string;
    full_name: string;
    role_code: string;
  }>;
}

export interface ForensicCaseItem {
  id: number;
  case_uid: string;
  case_code: string;
  incident_id: number | null;
  incident_code: string | null;
  containment_request_id: number | null;
  exam_id: number | null;
  centre_id: number | null;
  centre_code: string | null;
  centre_name: string | null;
  paper_id: number | null;
  paper_code: string | null;
  paper_version: number | null;
  title: string;
  description: string;
  severity: 'medium' | 'high' | 'critical';
  trigger_source: string;
  status: ForensicCaseStatus;
  allow_multiple_for_incident: boolean;
  assigned_investigator_user_id: number | null;
  assigned_investigator_username: string | null;
  created_by_username: string;
  opened_at: string | null;
  assigned_at: string | null;
  last_activity_at: string | null;
  closed_at: string | null;
  closed_by_username: string | null;
  closure_reason: string | null;
  final_findings_summary: string | null;
  integrity_warning: boolean;
  integrity_warning_reason: string | null;
  evidence_count: number;
  findings_count: number;
  reports_count: number;
  created_at: string | null;
}

export interface EvidenceCustodyEventItem {
  id: number;
  evidence_id?: number;
  sequence_number: number;
  actor_username: string;
  actor_role: string;
  action: string;
  timestamp: string | null;
  previous_custody_hash: string;
  current_custody_hash: string;
  reason: string;
  signature_algorithm: string | null;
  signing_key_id?: string | null;
}

export interface ForensicAnnotationItem {
  id: number;
  annotation_uid: string;
  version_number: number;
  parent_annotation_id: number | null;
  content: string;
  author_username: string;
  author_role: string;
  created_at: string | null;
}

export interface ForensicEvidenceItem {
  id: number;
  evidence_uid: string;
  evidence_code: string;
  case_id: number;
  category: string;
  source_system: string;
  source_table: string;
  source_record_id: string;
  original_content_hash: string;
  evidence_integrity_hash: string;
  collection_timestamp: string | null;
  source_timestamp: string | null;
  collector_username: string;
  preservation_status: string;
  integrity_status: ForensicIntegrityStatus;
  sentinel_chain_verified: boolean | null;
  last_verified_at: string | null;
  verification_note: string | null;
  custody_count: number;
  annotations_count: number;
  original_snapshot?: Record<string, unknown>;
  metadata?: Record<string, unknown>;
  custody_events?: EvidenceCustodyEventItem[];
  annotations?: ForensicAnnotationItem[];
}

export interface ForensicTimelineEntry {
  timestamp: string | null;
  source: string;
  event_type: string;
  summary: string;
  actor_or_device: string | null;
  centre_code: string | null;
  paper_id: number | null;
  paper_version: number | null;
  evidence_ref: string | null;
  integrity_status: string;
  delayed_offline_sync: boolean;
  sync_lag_seconds?: number;
  original_timestamp: string | null;
  received_timestamp: string | null;
}

export interface ForensicCorrelationItem {
  correlation_id: string;
  relationship_type: 'cryptographically_verified' | 'directly_observed' | 'inferred' | 'unresolved';
  source_entity: string;
  target_entity: string;
  why_linked: string;
  caveat: string;
}

export interface ForensicAttributionItem {
  subject_type: string;
  subject_identity: string;
  confidence_level: ForensicConfidenceLevel;
  supporting_evidence: string[];
  contradicting_evidence: string[];
  missing_evidence: string[];
  explanation: string;
}

export interface ForensicFindingItem {
  id: number;
  finding_uid: string;
  finding_code: string;
  case_id: number;
  category: string;
  title: string;
  description: string;
  supporting_evidence_ids: number[];
  contradicting_evidence_ids: number[];
  confidence_level: ForensicConfidenceLevel;
  investigation_notes: string;
  investigator_username: string;
  review_status: 'draft' | 'submitted_for_review' | 'verified' | 'rejected';
  reviewed_by_username: string | null;
  reviewed_at: string | null;
  review_note: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface ForensicReportItem {
  id: number;
  report_uid: string;
  report_code: string;
  case_id: number;
  version_number: number;
  parent_report_id: number | null;
  report_content: Record<string, unknown>;
  evidence_ids: number[];
  integrity_hash: string;
  author_username: string;
  review_status: 'draft' | 'under_review' | 'finalized' | 'superseded';
  reviewed_by_username: string | null;
  approved_by_username: string | null;
  finalization_timestamp: string | null;
  amendment_reason: string | null;
  created_at: string | null;
}

export interface ForensicCaseDetail {
  case: ForensicCaseItem;
  evidence: ForensicEvidenceItem[];
  custody_chain: EvidenceCustodyEventItem[];
  timeline: {
    case_code: string;
    timezone_note: string;
    total_events: number;
    delayed_offline_events: number;
    timeline: ForensicTimelineEntry[];
    unobserved_gaps: Array<{
      gap_start: string;
      gap_end: string;
      duration_seconds: number;
      reason: string;
    }>;
  };
  correlation: {
    case_code: string;
    evidence_count: number;
    correlations: ForensicCorrelationItem[];
  };
  attribution: {
    case_code: string;
    automated_guilt_determination: boolean;
    policy_notice: string;
    assessments: ForensicAttributionItem[];
  };
  findings: ForensicFindingItem[];
  reports: ForensicReportItem[];
}

// --- Stage 1: SMS Offline Release Capsules (<=200B) ---
export interface HardwareSecurityStatus {
  tpm_available: boolean;
  hardware_backed: boolean;
  platform: string;
  mode_label: string;
  detail: string;
}

export interface SmsReleaseCapsuleItem {
  id: number;
  capsule_uid: string;
  capsule_code: string;
  exam_id: number;
  centre_id: number;
  centre_code: string | null;
  centre_name: string | null;
  paper_id: number;
  paper_version: number;
  release_request_id: number;
  epoch: number;
  valid_from: string;
  valid_until: string;
  package_hash: string;
  capsule_sha256: string;
  capsule_byte_length: number;
  capsule_b64: string;
  sms_segments: string[];
  qr_payload: string;
  provider_name: string;
  recipient_phone: string | null;
  provider_message_id: string | null;
  delivery_status: string;
  attempt_count: number;
  centre_acknowledged: boolean;
  acknowledged_at: string | null;
  ack_device_uid: string | null;
  error_detail: string | null;
  created_at: string;
}

export interface SmsCapsuleListResponse {
  exam_id: number;
  total: number;
  hardware_security: HardwareSecurityStatus;
  capsules: SmsReleaseCapsuleItem[];
}

export interface SmsCapsuleIssueResponse {
  exam_id: number;
  issued_count: number;
  hardware_security: HardwareSecurityStatus;
  capsules: SmsReleaseCapsuleItem[];
}

// --- Stage 2: Provable Paper Traceability ---
export interface ExamOverlapAnalysis {
  exam_id: number;
  exam_code: string;
  job_id: number;
  paper_count: number;
  questions_per_paper: number;
  configured_max_allowed_overlap: number | null;
  total_pairs: number;
  min_overlap: number;
  max_overlap: number;
  mean_overlap: number;
  median_overlap: number;
  p95_overlap: number;
  std_overlap: number;
  max_overlap_pct: number;
  mean_overlap_pct: number;
  histogram: Array<{ shared_questions: number; pair_count: number }>;
  top_pairs: Array<{
    paper_a_id: number;
    paper_a_code: string;
    centre_a_code: string;
    paper_b_id: number;
    paper_b_code: string;
    centre_b_code: string;
    shared_questions: number;
    overlap_pct: number;
  }>;
  provable_uniqueness_k: number;
  all_full_papers_unique: boolean;
  high_overlap_pairs_count: number;
  has_pre_exam_manifest_commit: boolean;
  latest_commit_id: number | null;
  latest_commit_code: string | null;
  latest_merkle_root: string | null;
}

export interface PaperManifestCommitItem {
  id: number;
  commit_code: string;
  exam_id: number;
  job_id: number;
  commit_version: number;
  merkle_root: string;
  leaf_count: number;
  max_pairwise_overlap: number;
  mean_pairwise_overlap: number;
  signing_key_id: string;
  external_anchor_ref?: string;
  committed_by: string;
  created_at: string;
}

export interface ManifestInclusionProofResult {
  commit_id: number;
  commit_code: string;
  commit_version: number;
  exam_id: number;
  centre_id: number;
  paper_id: number;
  leaf_index: number;
  leaf_hash: string;
  recomputed_leaf_hash: string;
  merkle_root: string;
  siblings: Array<{ position: 'left' | 'right'; hash: string }>;
  inclusion_verified: boolean;
  external_anchor_exists: boolean;
  external_signature_verified: boolean;
}

export interface LeakMatchCandidate {
  centre_id: number;
  centre_code: string;
  centre_name: string;
  paper_id: number;
  paper_code: string;
  paper_version: number;
  matching_count: number;
  total_leaked_matched: number;
  contradiction_count: number;
  consistent_subset: boolean;
  matching_question_ids: number[];
  contradictory_question_ids: number[];
  manifest_leaf_hash: string | null;
}

export interface LeakMatchResult {
  report_id: number;
  report_code: string;
  exam_id: number;
  commit_id: number | null;
  commit_code: string | null;
  merkle_root: string | null;
  extraction_method: string;
  input_mode: string;
  matched_question_ids: number[];
  unmatched_snippets: string[];
  attribution_status: 'unique_match' | 'ambiguous_multiple' | 'no_consistent_match' | 'insufficient_questions';
  explanation: string;
  merkle_proof_verified: boolean;
  top_candidate_merkle_proof: ManifestInclusionProofResult | null;
  consistent_candidate_count: number;
  ranked_candidates: LeakMatchCandidate[];
  created_at: string;
}

// --- Stage 3: VAYRON PULSE Statistical Anomaly Engine ---
export interface PulseFindingItem {
  id: number;
  finding_code: string;
  finding_type: 'centre_anomaly' | 'student_person_fit' | 'collusion_pair';
  centre_id: number;
  student_id: number | null;
  partner_student_id: number | null;
  risk_score: number;
  z_score: number;
  p_value: number;
  fdr_q_value: number;
  severity: 'low' | 'medium' | 'high' | 'critical';
  review_status: 'advisory' | 'confirmed_review' | 'dismissed';
  details: Record<string, unknown>;
  reviewed_by: string | null;
  review_note: string | null;
}

export interface PulseCentreSummary {
  centre_id: number;
  centre_code: string;
  centre_name: string;
  submission_count: number;
  observed_accuracy: number;
  paper_difficulty_expected_accuracy: number;
  difficulty_controlled_residual: number;
  centre_residual_z: number;
  mean_person_fit_z: number;
  mean_fast_leak_signal: number;
  aberrant_student_fraction: number;
  significant_collusion_pairs: number;
  risk_score: number;
  severity: string;
  flagged: boolean;
}

export interface PulseAnalysisRunItem {
  id: number;
  run_code: string;
  exam_id: number;
  status: 'completed' | 'insufficient_data' | 'failed';
  submission_count: number;
  centre_count: number;
  question_count: number;
  timing_coverage_pct: number;
  flagged_centres_count: number;
  flagged_pairs_count: number;
  summary: {
    timing_telemetry_available?: boolean;
    timing_coverage_pct?: number;
    policy_notice?: string;
    centre_summaries?: PulseCentreSummary[];
    note?: string;
  };
  irt_items: Array<{
    question_id: number;
    question_code: string;
    difficulty: string;
    n_obs: number;
    a: number;
    b: number;
    c: number;
    b_std_err: number;
    empirical_p: number;
  }>;
  advisory_incident_ids: number[];
  triggered_by: string;
  created_at: string;
  findings: PulseFindingItem[];
}

// --- Stage 4: Question Exposure Ledger & Capacity ---
export type QuestionExposureState = 'ACTIVE' | 'REVIEW_REQUIRED' | 'RESTRICTED' | 'RETIRED';

export interface BankExposureHealth {
  exam_id: number | null;
  exam_code: string | null;
  total_questions: number;
  counts_by_state: Record<QuestionExposureState, number>;
  usable_remaining: number;
  retired_or_restricted: number;
  summary_line: string;
  can_satisfy_exam_constraints: boolean;
  topic_shortfalls: Array<{
    topic_id: number;
    topic_code: string;
    required_per_paper: number;
    remaining_eligible: number;
  }>;
  difficulty_shortfalls: Array<{
    difficulty: string;
    required_per_paper: number;
    remaining_eligible: number;
  }>;
}

export interface QuestionExposureEventItem {
  id: number;
  event_code: string;
  question_id: number;
  question_code: string | null;
  exam_id: number | null;
  source_system: string;
  source_ref: string | null;
  previous_state: QuestionExposureState;
  new_state: QuestionExposureState;
  reason: string;
  actor_username: string;
  created_at: string;
}

// --- Stage 5 & 6: VAYRON RADAR & Screen Watermark ---
export interface RadarSightingItem {
  id: number;
  sighting_code: string;
  exam_id: number;
  source_adapter: string;
  source_channel: string;
  source_url: string | null;
  is_mock_source: boolean;
  content_sha256: string;
  raw_excerpt: string;
  extraction_method: string;
  matched_question_ids: number[];
  candidate_centres: Array<Record<string, unknown>>;
  attribution_status: string;
  confidence_score: number;
  severity: 'low' | 'medium' | 'high' | 'critical';
  review_status: 'queued' | 'confirmed_leak' | 'false_positive';
  sighting_count: number;
  incident_id: number | null;
  exposure_updated: boolean;
  reviewed_by: string | null;
  review_note: string | null;
  first_seen_at: string;
  last_seen_at: string;
  deduplicated?: boolean;
}

export interface WatermarkDecodeResult {
  decoded: boolean;
  reason?: string;
  confidence?: number;
  image_sha256?: string;
  payload_hex?: string;
  token_code?: string | null;
  exam_id?: number;
  exam_code?: string | null;
  centre_id?: number;
  centre_code?: string | null;
  student_id?: number | null;
  candidate_code?: string | null;
  student_name?: string | null;
  assignment_id?: number;
  paper_id?: number | null;
  paper_version?: number;
  seat_number?: string | null;
  forensic_evidence_code?: string | null;
}
