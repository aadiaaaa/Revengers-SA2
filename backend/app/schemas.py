from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


DifficultyLevel = Literal["easy", "medium", "hard"]
CorrectOption = Literal["A", "B", "C", "D"]
QuestionStatus = Literal["active", "draft", "retired"]


# --- Topics ---
class TopicBase(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=120)
    description: str | None = None
    display_order: int = Field(default=0, ge=0)
    is_active: bool = True


class TopicCreate(TopicBase):
    pass


class TopicUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=2, max_length=32)
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = None
    display_order: int | None = Field(default=None, ge=0)
    is_active: bool | None = None


class TopicOut(TopicBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    question_count: int = 0
    active_question_count: int = 0
    easy_count: int = 0
    medium_count: int = 0
    hard_count: int = 0
    total_usage: int = 0
    created_at: datetime
    updated_at: datetime


# --- Setters ---
class SetterBase(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=180)
    department: str = Field(..., min_length=2, max_length=120)
    primary_topic_id: int | None = None
    is_active: bool = True


class SetterCreate(SetterBase):
    pass


class SetterUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=2, max_length=32)
    name: str | None = Field(default=None, min_length=2, max_length=120)
    email: str | None = Field(default=None, min_length=5, max_length=180)
    department: str | None = Field(default=None, min_length=2, max_length=120)
    primary_topic_id: int | None = None
    is_active: bool | None = None


class SetterOut(SetterBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    primary_topic_name: str | None = None
    question_count: int = 0
    active_question_count: int = 0
    total_usage: int = 0
    created_at: datetime
    updated_at: datetime


# --- Questions ---
class QuestionBase(BaseModel):
    code: str = Field(..., min_length=2, max_length=40)
    topic_id: int
    setter_id: int
    stem: str = Field(..., min_length=5)
    option_a: str = Field(..., min_length=1)
    option_b: str = Field(..., min_length=1)
    option_c: str = Field(..., min_length=1)
    option_d: str = Field(..., min_length=1)
    correct_option: CorrectOption
    difficulty: DifficultyLevel
    marks: int = Field(default=1, ge=1, le=20)
    status: QuestionStatus = "active"


class QuestionCreate(QuestionBase):
    pass


class QuestionUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=2, max_length=40)
    topic_id: int | None = None
    setter_id: int | None = None
    stem: str | None = Field(default=None, min_length=5)
    option_a: str | None = Field(default=None, min_length=1)
    option_b: str | None = Field(default=None, min_length=1)
    option_c: str | None = Field(default=None, min_length=1)
    option_d: str | None = Field(default=None, min_length=1)
    correct_option: CorrectOption | None = None
    difficulty: DifficultyLevel | None = None
    marks: int | None = Field(default=None, ge=1, le=20)
    status: QuestionStatus | None = None


class QuestionOut(QuestionBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    exposure_state: str = "ACTIVE"
    usage_count: int
    content_hash: str
    topic_code: str = ""
    topic_name: str = ""
    setter_code: str = ""
    setter_name: str = ""
    created_at: datetime
    updated_at: datetime


class QuestionListResponse(BaseModel):
    items: list[QuestionOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class BulkImportResult(BaseModel):
    inserted: int
    skipped_duplicates: int
    errors: list[str]


# --- Centres ---
class CentreBase(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=160)
    city: str = Field(..., min_length=2, max_length=100)
    region: str = Field(..., min_length=2, max_length=80)
    capacity: int = Field(default=300, ge=1)
    connectivity_mode: Literal["online", "offline"] = "online"
    is_active: bool = True


class CentreCreate(CentreBase):
    pass


class CentreOut(CentreBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    key_fingerprint: str | None = None
    created_at: datetime


class CentreListResponse(BaseModel):
    items: list[CentreOut]
    total: int
    page: int
    page_size: int
    total_pages: int


# --- Exams ---
class ExamBase(BaseModel):
    code: str = Field(..., min_length=2, max_length=40)
    title: str = Field(..., min_length=3, max_length=180)
    description: str | None = None
    total_questions: int = Field(default=90, ge=1)
    questions_per_topic: int = Field(default=9, ge=1)
    max_per_setter: int = Field(default=6, ge=1)
    marks_per_question: int = Field(default=1, ge=1)
    total_marks: int = Field(default=90, ge=1)
    target_centres: int = Field(default=500, ge=1)
    target_easy: int = Field(default=27, ge=0)
    target_medium: int = Field(default=45, ge=0)
    target_hard: int = Field(default=18, ge=0)
    difficulty_tolerance: int = Field(default=0, ge=0)
    max_allowed_overlap: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_totals(self) -> "ExamBase":
        if self.target_easy + self.target_medium + self.target_hard != self.total_questions:
            raise ValueError("target_easy + target_medium + target_hard must equal total_questions")
        if self.total_marks != self.total_questions * self.marks_per_question:
            raise ValueError("total_marks must equal total_questions * marks_per_question")
        return self


class ExamCreate(ExamBase):
    pass


class ExamUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=180)
    description: str | None = None
    total_questions: int | None = Field(default=None, ge=1)
    questions_per_topic: int | None = Field(default=None, ge=1)
    max_per_setter: int | None = Field(default=None, ge=1)
    marks_per_question: int | None = Field(default=None, ge=1)
    total_marks: int | None = Field(default=None, ge=1)
    target_centres: int | None = Field(default=None, ge=1)
    target_easy: int | None = Field(default=None, ge=0)
    target_medium: int | None = Field(default=None, ge=0)
    target_hard: int | None = Field(default=None, ge=0)
    difficulty_tolerance: int | None = Field(default=None, ge=0)
    max_allowed_overlap: int | None = Field(default=None, ge=0)


class ExamOut(ExamBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: str
    active_job_id: int | None = None
    created_at: datetime
    updated_at: datetime


# --- Validation ---
class ValidationIssue(BaseModel):
    code: str
    severity: Literal["error", "warning", "info"]
    category: str
    message: str
    remediation: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class BankValidationReport(BaseModel):
    exam_id: int
    exam_code: str
    is_valid: bool
    checked_at: datetime
    summary: dict[str, Any]
    issues: list[ValidationIssue]


# --- Generation Jobs ---
class GenerationRequest(BaseModel):
    exam_id: int
    seed: int = Field(default=202601, ge=1, le=2_147_483_647)
    paper_count: int | None = Field(default=None, ge=1, le=5000)
    run_async: bool = False
    auto_integrate: bool = True
    bank_version: str = Field(default="QB-V1", min_length=2, max_length=48)
    max_allowed_overlap: int | None = Field(default=None, ge=0)


class GenerationJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    exam_id: int
    exam_code: str = ""
    exam_title: str = ""
    status: str
    seed: int
    max_allowed_overlap: int | None = None
    requested_papers: int
    generated_papers: int
    progress_pct: float
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = None
    validation_summary: dict[str, Any] = Field(default_factory=dict)
    overlap_metrics: dict[str, Any] = Field(default_factory=dict)
    usage_metrics: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    propagation_status: str | None = None
    propagation_error: str | None = None
    merkle_registry_id: int | None = None
    merkle_root: str | None = None
    release_request_id: int | None = None
    created_at: datetime


# --- Papers ---
class PaperSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    exam_id: int
    job_id: int
    centre_id: int
    centre_code: str
    centre_name: str
    centre_city: str
    centre_region: str
    paper_code: str
    question_set_hash: str
    total_questions: int
    total_marks: int
    easy_count: int
    medium_count: int
    hard_count: int
    max_setter_count: int
    distinct_setters: int
    max_overlap_with_other: int
    mean_overlap_with_other: float
    is_valid: bool
    bank_version: str = "QB-V1"
    lifecycle_status: str = "GENERATED"
    creator_username: str = "system-admin"
    merkle_registry_id: int | None = None
    merkle_leaf_hash: str | None = None
    merkle_root: str | None = None
    merkle_registered_at: datetime | None = None
    release_request_id: int | None = None
    authorized_at: datetime | None = None
    released_at: datetime | None = None
    created_at: datetime


class PaperListResponse(BaseModel):
    items: list[PaperSummaryOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class PaperQuestionItemOut(BaseModel):
    position: int
    marks: int
    question_id: int
    question_code: str
    topic_id: int
    topic_code: str
    topic_name: str
    setter_id: int
    setter_code: str
    setter_name: str
    difficulty: DifficultyLevel
    stem: str
    option_a: str
    option_b: str
    option_c: str
    option_d: str
    correct_option: CorrectOption
    global_usage_count: int


class OverlapNeighborOut(BaseModel):
    paper_id: int
    paper_code: str
    centre_code: str
    centre_name: str
    shared_questions: int
    overlap_pct: float


class PaperDetailOut(PaperSummaryOut):
    validation_details: dict[str, Any]
    topic_breakdown: list[dict[str, Any]]
    setter_breakdown: list[dict[str, Any]]
    questions: list[PaperQuestionItemOut]
    nearest_neighbors: list[OverlapNeighborOut]


# --- Dashboard Overview ---
class DashboardOverviewOut(BaseModel):
    bank_totals: dict[str, int]
    difficulty_distribution: dict[str, int]
    topic_stats: list[dict[str, Any]]
    setter_stats: list[dict[str, Any]]
    active_exam: ExamOut | None = None
    latest_job: GenerationJobOut | None = None
    validation_snapshot: BankValidationReport | None = None


# --- Feature 2: Cryptographic Protection & Encrypted Packages ---
class CryptoStatusOut(BaseModel):
    provider_metadata: dict[str, Any]
    active_exam_id: int | None = None
    active_exam_code: str | None = None
    active_job_id: int | None = None
    total_papers: int = 0
    encrypted_count: int = 0
    not_generated_count: int = 0
    signature_verified_count: int = 0
    integrity_verified_count: int = 0
    verification_failed_count: int = 0
    locked_count: int = 0


class PublicVerificationKeyOut(BaseModel):
    signing_key_id: str
    signature_algorithm: str = "Ed25519"
    public_key_pem: str


class CentrePackageRowOut(BaseModel):
    paper_id: int
    paper_code: str
    job_id: int
    exam_id: int
    exam_code: str
    centre_id: int
    centre_code: str
    centre_name: str
    centre_city: str
    centre_region: str
    package_id: int | None = None
    package_code: str | None = None
    package_version: int | None = None
    manifest_version: str | None = None
    algorithm: str | None = None
    kdf_algorithm: str | None = None
    signature_algorithm: str | None = None
    signing_key_id: str | None = None
    encryption_status: str  # 'not_generated' | 'encrypted' | 'failed'
    signature_status: str   # 'not_generated' | 'verified' | 'invalid' | 'unverified'
    integrity_status: str   # 'not_generated' | 'verified' | 'failed' | 'unverified'
    release_status: str     # 'not_generated' | 'locked'
    last_verified_at: datetime | None = None
    created_at: datetime | None = None


class CentrePackageListResponse(BaseModel):
    items: list[CentrePackageRowOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class PackageAuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_type: str
    outcome: str
    details: dict[str, Any]
    created_at: datetime


class EncryptedPackageDetailOut(BaseModel):
    id: int
    paper_id: int
    paper_code: str
    exam_id: int
    exam_code: str
    centre_id: int
    centre_code: str
    centre_name: str
    centre_city: str
    centre_region: str
    package_code: str
    package_version: int
    manifest_version: str
    algorithm: str
    kdf_algorithm: str
    signature_algorithm: str
    signing_key_id: str
    question_set_hash: str
    encrypted_questions_hash: str
    encrypted_answer_key_hash: str
    package_hash: str
    questions_nonce_b64: str
    answer_key_nonce_b64: str
    manifest_json: dict[str, Any]
    manifest_signature_b64: str
    encryption_status: str
    signature_status: str
    integrity_status: str
    release_status: str
    last_verified_at: datetime | None = None
    created_at: datetime
    audit_logs: list[PackageAuditLogOut] = Field(default_factory=list)


class GeneratePackageRequest(BaseModel):
    force_new_version: bool = False


class BulkGeneratePackagesRequest(BaseModel):
    exam_id: int | None = None
    job_id: int | None = None
    force_new_version: bool = False


class BulkGeneratePackagesResponse(BaseModel):
    job_id: int
    total_papers: int
    created_count: int
    reused_count: int
    duration_ms: int


class PackageVerificationOut(BaseModel):
    package_id: int
    package_code: str
    is_valid: bool
    signature_valid: bool
    metadata_bound_valid: bool
    questions_hash_valid: bool
    answer_key_hash_valid: bool
    package_hash_valid: bool
    failure_reasons: list[str]
    signature_status: str
    integrity_status: str
    release_status: str
    last_verified_at: datetime | None = None


class BulkVerifyPackagesRequest(BaseModel):
    exam_id: int | None = None
    job_id: int | None = None


class BulkVerifyPackagesResponse(BaseModel):
    job_id: int
    total_verified_checked: int
    verified_count: int
    failed_count: int
    failed_packages: list[dict[str, Any]]
    duration_ms: int


class StudentEncryptedBundleOut(BaseModel):
    """
    Centre/student-facing encrypted distribution payload.
    Strictly contains ciphertext + signed manifest only — NEVER plaintext answers or keys.
    """
    package_format_version: str
    package_code: str
    release_status: str
    manifest: dict[str, Any]
    manifest_signature_b64: str
    encrypted_questions: dict[str, str]
    encrypted_answer_key_present: bool


# --- Feature 3: Merkle Tree Assignment Registry & Tamper-Evident Proofs ---
class CreateRegistryRequest(BaseModel):
    exam_id: int | None = None
    job_id: int | None = None
    create_new_version: bool = False
    correction_reason: str | None = None
    initiated_by: str = Field(default="system-custodian", min_length=2, max_length=120)


class RegistryCommitmentOut(BaseModel):
    id: int
    registry_id: int
    signing_key_id: str
    signature_algorithm: str
    signature_b64: str
    canonical_commitment: dict[str, Any]
    commitment_hash: str
    archive_ref: str
    verification_status: str
    last_verified_at: datetime | None = None
    created_at: datetime


class AssignmentRegistryOut(BaseModel):
    id: int
    registry_code: str
    exam_id: int
    exam_code: str
    job_id: int
    registry_version: int
    merkle_root: str
    leaf_count: int
    status: str
    previous_registry_id: int | None = None
    correction_reason: str | None = None
    initiated_by: str
    created_at: datetime
    commitment: RegistryCommitmentOut | None = None


class RegistryLeafOut(BaseModel):
    id: int
    registry_id: int
    leaf_index: int
    centre_id: int
    centre_code: str
    centre_name: str
    paper_id: int
    package_id: int
    package_version: int
    question_set_hash: str
    encrypted_package_hash: str
    canonical_record: dict[str, Any]
    leaf_hash: str


class RegistryLeafListResponse(BaseModel):
    items: list[RegistryLeafOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class MerkleProofSibling(BaseModel):
    position: Literal["left", "right"]
    hash: str


class AssignmentInclusionProofOut(BaseModel):
    registry_id: int
    registry_code: str
    registry_version: int
    centre_code: str
    centre_name: str
    leaf_index: int
    leaf_hash: str
    merkle_root: str
    siblings: list[MerkleProofSibling]
    assignment_record: dict[str, Any]
    signing_key_id: str | None = None
    root_signature_b64: str | None = None


class VerifyInclusionProofRequest(BaseModel):
    registry_id: int | None = None
    assignment_record: dict[str, Any]
    leaf_hash: str
    siblings: list[MerkleProofSibling]
    trusted_merkle_root: str | None = None


class VerifyInclusionProofResponse(BaseModel):
    is_valid: bool
    leaf_hash_valid: bool
    commitment_signature_valid: bool | None = None
    reconstructed_root: str
    expected_root: str
    failure_reason: str | None = None


class RegistryIntegrityReportOut(BaseModel):
    registry_id: int
    registry_code: str
    exam_id: int
    registry_version: int
    is_valid: bool
    commitment_signature_valid: bool
    archive_matches_db: bool
    merkle_tree_reconstructed_valid: bool
    live_assignments_match: bool
    trusted_merkle_root: str
    reconstructed_merkle_root: str
    leaf_count: int
    mismatches: list[dict[str, Any]]
    failure_reasons: list[str]
    verified_at: datetime


class ExportedCommitmentBundleOut(BaseModel):
    archive_ref: str
    registry_code: str
    commitment: dict[str, Any]
    commitment_hash: str
    signature_b64: str
    signing_key_id: str


# --- Feature 4: Trustee Release Authorization & Offline Centre Unlocking ---
class TrusteeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    role: str
    email: str
    key_id: str
    public_key_pem: str
    status: str
    revoked_at: datetime | None = None
    created_at: datetime


class CreateReleaseRequestIn(BaseModel):
    exam_id: int | None = None
    registry_id: int | None = None
    release_scope: Literal["all_centres", "online_only", "offline_only", "single_centre"] = "all_centres"
    target_centre_id: int | None = None
    window_minutes: int = Field(default=240, ge=5, le=10080)
    initiated_by: str = Field(default="examination-controller", min_length=2, max_length=120)


class TrusteeApprovalIn(BaseModel):
    trustee_id: int
    canonical_payload: dict[str, Any]
    signature_b64: str


class TrusteeApprovalOut(BaseModel):
    id: int
    release_request_id: int
    trustee_id: int
    trustee_code: str
    trustee_name: str
    trustee_role: str
    key_id: str
    approval_nonce: str
    payload_hash: str
    signature_verified: bool
    approved_at: datetime


class ReleaseCertificateOut(BaseModel):
    id: int
    release_request_id: int
    certificate_code: str
    exam_id: int
    registry_id: int
    registry_version: int
    merkle_root: str
    approval_count: int
    trustee_approval_ids: list[int]
    certificate_hash: str
    authority_key_id: str
    authority_signature_b64: str
    created_at: datetime


class ReleaseRequestOut(BaseModel):
    id: int
    request_code: str
    exam_id: int
    exam_code: str
    registry_id: int
    registry_version: int
    merkle_root: str
    release_scope: str
    target_centre_id: int | None = None
    quorum_required: int
    approval_count: int
    window_start: datetime
    window_end: datetime
    expires_at: datetime
    status: str
    initiated_by: str
    revoked_reason: str | None = None
    created_at: datetime
    approvals: list[TrusteeApprovalOut] = Field(default_factory=list)
    certificate: ReleaseCertificateOut | None = None


class AuthorizeReleaseResponse(BaseModel):
    certificate: ReleaseCertificateOut
    tokens_issued: int
    max_token_bytes: int


class PrestageOfflineRequest(BaseModel):
    exam_id: int | None = None
    registry_id: int | None = None
    centre_codes: list[str] | None = None


class PrestageOfflineResponse(BaseModel):
    registry_id: int
    registry_version: int
    offline_centres_prestaged: int


class ReleaseTokenOut(BaseModel):
    id: int
    release_request_id: int
    centre_id: int
    centre_code: str
    centre_name: str
    connectivity_mode: str
    package_id: int
    token_byte_length: int
    token_sha256: str
    token_b64: str
    issuer_key_id: str
    window_start: datetime
    expires_at: datetime
    status: str
    created_at: datetime


class CentreReleaseDashboardRow(BaseModel):
    centre_id: int
    centre_code: str
    centre_name: str
    city: str
    region: str
    connectivity_mode: str
    key_provisioned: bool
    envelope_ready: bool
    prestaged_offline: bool
    token_issued: bool
    token_byte_length: int | None = None
    token_status: str | None = None
    unlocked: bool
    last_event: str | None = None
    last_event_outcome: str | None = None


class CentreReleaseDashboardResponse(BaseModel):
    summary: dict[str, int]
    items: list[CentreReleaseDashboardRow]
    total: int
    page: int
    page_size: int
    total_pages: int


class CentreUnlockRequest(BaseModel):
    token_b64: str


class CentreUnlockReceiptOut(BaseModel):
    unlocked: bool
    receipt: dict[str, Any]


class ReleaseEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    exam_id: int | None = None
    centre_id: int | None = None
    release_request_id: int | None = None
    package_id: int | None = None
    event_type: str
    mode: str
    outcome: str
    details: dict[str, Any]
    created_at: datetime


# --- Dedicated EXAM_TRUSTEE Portal Schemas ---
class TrusteeRejectionOut(BaseModel):
    id: int
    release_request_id: int
    trustee_id: int
    trustee_code: str
    trustee_name: str
    trustee_role: str
    key_id: str
    rejection_nonce: str
    payload_hash: str
    signature_verified: bool
    reason: str
    rejected_at: datetime


class AssignedExamSummaryOut(BaseModel):
    id: int
    code: str
    title: str
    total_questions: int
    total_marks: int
    target_centres: int
    status: str


class TrusteePortalProfileOut(BaseModel):
    id: int
    code: str
    name: str
    role: str
    email: str
    key_id: str
    key_fingerprint: str
    public_key_pem: str
    status: str
    signing_key_status: str
    mfa_status: str
    last_authenticated_at: datetime | None = None
    assigned_exams: list[AssignedExamSummaryOut] = Field(default_factory=list)
    revoked_at: datetime | None = None
    created_at: datetime
    approval_history: list[TrusteeApprovalOut] = Field(default_factory=list)
    rejection_history: list[TrusteeRejectionOut] = Field(default_factory=list)


class TrusteeAuthLoginIn(BaseModel):
    trustee_code: str = Field(min_length=2, max_length=32)
    token: str = Field(min_length=8)


class TrusteeAuthLoginOut(BaseModel):
    role: Literal["EXAM_TRUSTEE"] = "EXAM_TRUSTEE"
    authenticated: bool
    profile: TrusteePortalProfileOut


class TrusteeIntegrityCheckResponse(BaseModel):
    release_request_id: int
    exam_id: int
    registry_id: int
    registry_code: str
    registry_version: int
    merkle_root: str
    overall_status: Literal["verified", "failed", "pending", "not_available"]
    checked_at: datetime
    checks: dict[str, Literal["verified", "failed", "pending", "not_available"]]
    sample_proof_centre_code: str | None = None
    sample_proof_valid: bool | None = None
    package_verified_count: int = 0
    package_total_count: int = 0
    failure_reasons: list[str] = Field(default_factory=list)


class TrusteePortalRequestRowOut(BaseModel):
    id: int
    request_code: str
    exam_id: int
    exam_code: str
    exam_title: str
    exam_total_questions: int
    exam_total_marks: int
    registry_id: int
    registry_code: str
    registry_version: int
    merkle_root: str
    commitment_status: str
    release_scope: str
    target_centre_id: int | None = None
    total_assigned_centres: int
    online_centres: int
    offline_centres: int
    quorum_required: int
    approval_count: int
    rejection_count: int
    display_status: Literal[
        "pending",
        "awaiting_quorum",
        "quorum_reached",
        "authorized",
        "rejected",
        "expired",
        "revoked",
    ]
    raw_status: str
    window_start: datetime
    window_end: datetime
    expires_at: datetime
    initiated_by: str
    revoked_reason: str | None = None
    created_at: datetime
    my_decision: Literal["approved", "rejected", "pending"]
    approvals: list[TrusteeApprovalOut] = Field(default_factory=list)
    rejections: list[TrusteeRejectionOut] = Field(default_factory=list)
    certificate: ReleaseCertificateOut | None = None
    package_summary: dict[str, int] = Field(default_factory=dict)
    trustees: list[TrusteeOut] = Field(default_factory=list)


class TrusteeApproveRequestIn(BaseModel):
    trustee_id: int | None = None
    confirm_verification: bool = False
    canonical_payload: dict[str, Any] | None = None
    signature_b64: str | None = None


class TrusteeRejectRequestIn(BaseModel):
    trustee_id: int | None = None
    reason: str = Field(min_length=3, max_length=500)
    canonical_payload: dict[str, Any] | None = None
    signature_b64: str | None = None


class TrusteeCentreReadinessRowOut(BaseModel):
    centre_id: int
    centre_code: str
    centre_name: str
    city: str
    region: str
    connectivity_mode: str
    assigned_paper_id: int
    assigned_paper_code: str
    package_code: str
    package_sha256_prefix: str
    package_verification_status: Literal["verified", "failed", "pending", "not_available"]
    prestaged_offline: bool
    offline_vault_status: Literal["ready", "not_staged", "not_applicable"]
    envelope_ready: bool
    last_sync_at: datetime | None = None
    release_eligible: Literal["ready", "not_ready", "verification_failed"]


class TrusteeCentreReadinessResponse(BaseModel):
    summary: dict[str, int]
    items: list[TrusteeCentreReadinessRowOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class TrusteeAuditRecordOut(BaseModel):
    id: int
    source: Literal["release_event", "package_audit"]
    event_id: str
    actor: str
    event_type: str
    mode: str
    verification_status: Literal["verified", "failed"]
    details: dict[str, Any]
    timestamp: datetime


class TrusteeSecurityAlertOut(BaseModel):
    id: int
    severity: Literal["critical", "high", "medium"]
    alert_type: str
    title: str
    description: str
    investigation_status: Literal["open", "resolved"]
    exam_id: int | None = None
    release_request_id: int | None = None
    centre_id: int | None = None
    timestamp: datetime


class TrusteeMonitoringOut(BaseModel):
    summary: dict[str, int]
    active_request: TrusteePortalRequestRowOut | None = None
    events: list[TrusteeAuditRecordOut] = Field(default_factory=list)


class TrusteeOverviewOut(BaseModel):
    pending_requests: int
    awaiting_quorum_requests: int
    approved_releases: int
    rejected_requests: int
    active_exams: list[AssignedExamSummaryOut]
    active_request: TrusteePortalRequestRowOut | None = None
    open_alerts_count: int
    recent_activity: list[TrusteeAuditRecordOut]
    trustee: TrusteePortalProfileOut


class PaperLifecycleSummaryOut(BaseModel):
    exam_id: int
    exam_code: str
    active_job_id: int | None = None
    total_papers: int
    lifecycle_counts: dict[str, int]
    merkle_registered_count: int
    awaiting_authorization_count: int
    authorized_count: int
    released_count: int
    latest_registry_id: int | None = None
    latest_registry_version: int | None = None
    latest_merkle_root: str | None = None
    latest_release_request_id: int | None = None
    latest_release_status: str | None = None
    outbox_status: str | None = None
    outbox_error: str | None = None


class CentrePaperFeedItemOut(BaseModel):
    paper_id: int
    paper_code: str
    exam_id: int
    exam_code: str
    job_id: int
    centre_id: int
    centre_code: str
    bank_version: str
    lifecycle_status: str
    creator_username: str
    question_set_hash: str
    merkle_registry_id: int | None = None
    merkle_leaf_hash: str | None = None
    merkle_root: str | None = None
    merkle_verified: bool
    package_code: str | None = None
    package_integrity_status: str | None = None
    release_request_id: int | None = None
    release_status: str | None = None
    authorized_at: datetime | None = None
    released_at: datetime | None = None
    created_at: datetime





