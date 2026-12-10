import type {
  AssignmentInclusionProof,
  ReleaseCertificate,
  Trustee,
  TrusteeApproval,
  VerifyInclusionProofResult,
} from './api';

export interface TrusteeRejection {
  id: number;
  release_request_id: number;
  trustee_id: number;
  trustee_code: string;
  trustee_name: string;
  trustee_role: string;
  key_id: string;
  rejection_nonce: string;
  payload_hash: string;
  signature_verified: boolean;
  reason: string;
  rejected_at: string;
}

export interface AssignedExamSummary {
  id: number;
  code: string;
  title: string;
  total_questions: number;
  total_marks: number;
  target_centres: number;
  status: string;
}

export interface TrusteePortalProfile {
  id: number;
  code: string;
  name: string;
  role: string;
  email: string;
  key_id: string;
  key_fingerprint: string;
  public_key_pem: string;
  status: 'active' | 'revoked';
  signing_key_status: string;
  mfa_status: string;
  last_authenticated_at: string | null;
  assigned_exams: AssignedExamSummary[];
  revoked_at: string | null;
  created_at: string;
  approval_history: TrusteeApproval[];
  rejection_history: TrusteeRejection[];
}

export interface TrusteeAuthLoginResponse {
  role: 'EXAM_TRUSTEE';
  authenticated: boolean;
  profile: TrusteePortalProfile;
}

export type TrusteeDisplayStatus =
  | 'pending'
  | 'awaiting_quorum'
  | 'quorum_reached'
  | 'authorized'
  | 'rejected'
  | 'expired'
  | 'revoked';

export interface TrusteePortalRequest {
  id: number;
  request_code: string;
  exam_id: number;
  exam_code: string;
  exam_title: string;
  exam_total_questions: number;
  exam_total_marks: number;
  registry_id: number;
  registry_code: string;
  registry_version: number;
  merkle_root: string;
  commitment_status: string;
  release_scope: string;
  target_centre_id: number | null;
  total_assigned_centres: number;
  online_centres: number;
  offline_centres: number;
  quorum_required: number;
  approval_count: number;
  rejection_count: number;
  display_status: TrusteeDisplayStatus;
  raw_status: string;
  window_start: string;
  window_end: string;
  expires_at: string;
  initiated_by: string;
  revoked_reason: string | null;
  created_at: string;
  my_decision: 'approved' | 'rejected' | 'pending';
  approvals: TrusteeApproval[];
  rejections: TrusteeRejection[];
  certificate: ReleaseCertificate | null;
  package_summary: { total: number; verified: number; failed: number };
  trustees: Trustee[];
}

export type VerificationState = 'verified' | 'failed' | 'pending' | 'not_available';

export interface TrusteeIntegrityReport {
  release_request_id: number;
  exam_id: number;
  registry_id: number;
  registry_code: string;
  registry_version: number;
  merkle_root: string;
  overall_status: VerificationState;
  checked_at: string;
  checks: {
    merkle_root_signature: VerificationState;
    merkle_inclusion_proof: VerificationState;
    assignment_integrity: VerificationState;
    package_sha256_hashes: VerificationState;
    registry_version_consistency: VerificationState;
    release_manifest_verification: VerificationState;
  };
  sample_proof_centre_code: string | null;
  sample_proof_valid: boolean | null;
  package_verified_count: number;
  package_total_count: number;
  failure_reasons: string[];
}

export interface TrusteeCentreReadinessRow {
  centre_id: number;
  centre_code: string;
  centre_name: string;
  city: string;
  region: string;
  connectivity_mode: 'online' | 'offline';
  assigned_paper_id: number;
  assigned_paper_code: string;
  package_code: string;
  package_sha256_prefix: string;
  package_verification_status: VerificationState;
  prestaged_offline: boolean;
  offline_vault_status: 'ready' | 'not_staged' | 'not_applicable';
  envelope_ready: boolean;
  last_sync_at: string | null;
  release_eligible: 'ready' | 'not_ready' | 'verification_failed';
}

export interface TrusteeCentreReadinessResponse {
  summary: {
    total: number;
    online: number;
    offline: number;
    ready: number;
    not_ready: number;
    verification_failed: number;
  };
  items: TrusteeCentreReadinessRow[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface TrusteeAuditRecord {
  id: number;
  source: 'release_event' | 'package_audit';
  event_id: string;
  actor: string;
  event_type: string;
  mode: string;
  verification_status: 'verified' | 'failed';
  details: Record<string, unknown>;
  timestamp: string;
}

export interface TrusteeSecurityAlert {
  id: number;
  severity: 'critical' | 'high' | 'medium';
  alert_type: string;
  title: string;
  description: string;
  investigation_status: 'open' | 'resolved';
  exam_id: number | null;
  release_request_id: number | null;
  centre_id: number | null;
  timestamp: string;
}

export interface TrusteeMonitoring {
  summary: {
    approvals: number;
    quorum_required: number;
    tokens_issued: number;
    online_unlocks: number;
    offline_unlocks: number;
    failed_attempts: number;
    expired_windows: number;
  };
  active_request: TrusteePortalRequest | null;
  events: TrusteeAuditRecord[];
}

export interface TrusteeOverview {
  pending_requests: number;
  awaiting_quorum_requests: number;
  approved_releases: number;
  rejected_requests: number;
  active_exams: AssignedExamSummary[];
  active_request: TrusteePortalRequest | null;
  open_alerts_count: number;
  recent_activity: TrusteeAuditRecord[];
  trustee: TrusteePortalProfile;
}

export type TrusteeInclusionProof = AssignmentInclusionProof;
export type TrusteeProofVerifyResult = VerifyInclusionProofResult;
