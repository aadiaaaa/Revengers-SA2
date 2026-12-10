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
