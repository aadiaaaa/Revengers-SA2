from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Topic(Base):
    __tablename__ = "topics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    questions: Mapped[list["Question"]] = relationship("Question", back_populates="topic")
    setters: Mapped[list["Setter"]] = relationship("Setter", back_populates="primary_topic")


class Setter(Base):
    __tablename__ = "setters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    department: Mapped[str] = mapped_column(String(120), nullable=False)
    primary_topic_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("topics.id", ondelete="SET NULL"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    primary_topic: Mapped[Topic | None] = relationship("Topic", back_populates="setters")
    questions: Mapped[list["Question"]] = relationship("Question", back_populates="setter")


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (
        CheckConstraint("correct_option IN ('A', 'B', 'C', 'D')", name="ck_questions_correct_option"),
        CheckConstraint("difficulty IN ('easy', 'medium', 'hard')", name="ck_questions_difficulty"),
        CheckConstraint("status IN ('active', 'draft', 'retired')", name="ck_questions_status"),
        CheckConstraint(
            "exposure_state IN ('ACTIVE', 'REVIEW_REQUIRED', 'RESTRICTED', 'RETIRED')",
            name="ck_questions_exposure_state",
        ),
        CheckConstraint("marks > 0", name="ck_questions_marks_positive"),
        CheckConstraint("usage_count >= 0", name="ck_questions_usage_non_negative"),
        Index("ix_questions_topic_status_diff", "topic_id", "status", "difficulty"),
        Index("ix_questions_setter_status", "setter_id", "status"),
        Index("ix_questions_usage_count", "usage_count"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    topic_id: Mapped[int] = mapped_column(Integer, ForeignKey("topics.id", ondelete="RESTRICT"), nullable=False)
    setter_id: Mapped[int] = mapped_column(Integer, ForeignKey("setters.id", ondelete="RESTRICT"), nullable=False)
    stem: Mapped[str] = mapped_column(Text, nullable=False)
    option_a: Mapped[str] = mapped_column(Text, nullable=False)
    option_b: Mapped[str] = mapped_column(Text, nullable=False)
    option_c: Mapped[str] = mapped_column(Text, nullable=False)
    option_d: Mapped[str] = mapped_column(Text, nullable=False)
    correct_option: Mapped[str] = mapped_column(String(1), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False)
    marks: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    exposure_state: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE")
    usage_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    content_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    topic: Mapped[Topic] = relationship("Topic", back_populates="questions")
    setter: Mapped[Setter] = relationship("Setter", back_populates="questions")
    paper_links: Mapped[list["PaperQuestion"]] = relationship("PaperQuestion", back_populates="question")


class Exam(Base):
    __tablename__ = "exams"
    __table_args__ = (
        CheckConstraint("total_questions > 0", name="ck_exams_total_questions_pos"),
        CheckConstraint("questions_per_topic > 0", name="ck_exams_q_per_topic_pos"),
        CheckConstraint("max_per_setter > 0", name="ck_exams_max_per_setter_pos"),
        CheckConstraint("marks_per_question > 0", name="ck_exams_marks_per_q_pos"),
        CheckConstraint("total_marks = total_questions * marks_per_question", name="ck_exams_total_marks_consistent"),
        CheckConstraint("target_centres > 0", name="ck_exams_target_centres_pos"),
        CheckConstraint("target_easy >= 0 AND target_medium >= 0 AND target_hard >= 0", name="ck_exams_diff_non_neg"),
        CheckConstraint("target_easy + target_medium + target_hard = total_questions", name="ck_exams_diff_sum"),
        CheckConstraint("difficulty_tolerance >= 0", name="ck_exams_diff_tol_non_neg"),
        CheckConstraint("status IN ('configured', 'generating', 'completed', 'failed')", name="ck_exams_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_questions: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    questions_per_topic: Mapped[int] = mapped_column(Integer, nullable=False, default=9)
    max_per_setter: Mapped[int] = mapped_column(Integer, nullable=False, default=6)
    marks_per_question: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    total_marks: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    target_centres: Mapped[int] = mapped_column(Integer, nullable=False, default=500)
    target_easy: Mapped[int] = mapped_column(Integer, nullable=False, default=27)
    target_medium: Mapped[int] = mapped_column(Integer, nullable=False, default=45)
    target_hard: Mapped[int] = mapped_column(Integer, nullable=False, default=18)
    difficulty_tolerance: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_allowed_overlap: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="configured")
    active_job_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("generation_jobs.id", name="fk_exams_active_job_id", ondelete="SET NULL", use_alter=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    jobs: Mapped[list["GenerationJob"]] = relationship(
        "GenerationJob",
        back_populates="exam",
        foreign_keys="GenerationJob.exam_id",
        cascade="all, delete-orphan",
    )
    papers: Mapped[list["Paper"]] = relationship("Paper", back_populates="exam", cascade="all, delete-orphan")


class Centre(Base):
    __tablename__ = "centres"
    __table_args__ = (
        CheckConstraint("capacity > 0", name="ck_centres_capacity_pos"),
        CheckConstraint("connectivity_mode IN ('online', 'offline')", name="ck_centres_connectivity_mode"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    region: Mapped[str] = mapped_column(String(80), nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False, default=300)
    connectivity_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="online")
    contact_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    x25519_public_key_b64: Mapped[str | None] = mapped_column(String(64), nullable=True)
    key_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    quarantined: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    quarantine_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    quarantined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    quarantined_by_username: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    papers: Mapped[list["Paper"]] = relationship("Paper", back_populates="centre")


class GenerationJob(Base):
    __tablename__ = "generation_jobs"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'running', 'completed', 'failed')", name="ck_jobs_status"),
        CheckConstraint("requested_papers > 0", name="ck_jobs_requested_pos"),
        CheckConstraint("generated_papers >= 0", name="ck_jobs_generated_non_neg"),
        Index("ix_generation_jobs_exam_created", "exam_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    seed: Mapped[int] = mapped_column(Integer, nullable=False, default=202601)
    max_allowed_overlap: Mapped[int | None] = mapped_column(Integer, nullable=True)
    requested_papers: Mapped[int] = mapped_column(Integer, nullable=False)
    generated_papers: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    progress_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    validation_summary: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    overlap_metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    usage_metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    exam: Mapped[Exam] = relationship("Exam", back_populates="jobs", foreign_keys=[exam_id])
    papers: Mapped[list["Paper"]] = relationship("Paper", back_populates="job", cascade="all, delete-orphan")


class Paper(Base):
    __tablename__ = "papers"
    __table_args__ = (
        UniqueConstraint("job_id", "centre_id", name="uq_papers_job_centre"),
        UniqueConstraint("job_id", "paper_code", name="uq_papers_job_code"),
        UniqueConstraint("job_id", "question_set_hash", name="uq_papers_job_hash"),
        CheckConstraint("total_questions > 0", name="ck_papers_total_q_pos"),
        CheckConstraint("total_marks > 0", name="ck_papers_total_marks_pos"),
        CheckConstraint(
            "lifecycle_status IN ('GENERATED', 'MERKLE_REGISTERED', 'AWAITING_AUTHORIZATION', 'AUTHORIZED', 'RELEASED')",
            name="ck_papers_lifecycle_status",
        ),
        CheckConstraint(
            "version_status IN ('prepared', 'encrypted', 'released', 'active', 'flagged', 'revoked', 'superseded')",
            name="ck_papers_version_status",
        ),
        Index("ix_papers_exam_job", "exam_id", "job_id"),
        Index("ix_papers_centre", "centre_id"),
        Index("ix_papers_lifecycle_status", "exam_id", "lifecycle_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    job_id: Mapped[int] = mapped_column(Integer, ForeignKey("generation_jobs.id", ondelete="CASCADE"), nullable=False)
    centre_id: Mapped[int] = mapped_column(Integer, ForeignKey("centres.id", ondelete="RESTRICT"), nullable=False)
    paper_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    question_set_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    total_questions: Mapped[int] = mapped_column(Integer, nullable=False)
    total_marks: Mapped[int] = mapped_column(Integer, nullable=False)
    easy_count: Mapped[int] = mapped_column(Integer, nullable=False)
    medium_count: Mapped[int] = mapped_column(Integer, nullable=False)
    hard_count: Mapped[int] = mapped_column(Integer, nullable=False)
    max_setter_count: Mapped[int] = mapped_column(Integer, nullable=False)
    distinct_setters: Mapped[int] = mapped_column(Integer, nullable=False)
    max_overlap_with_other: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    mean_overlap_with_other: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    is_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    validation_details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    bank_version: Mapped[str] = mapped_column(String(48), nullable=False, default="QB-V1")
    lifecycle_status: Mapped[str] = mapped_column(String(32), nullable=False, default="GENERATED")
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    version_status: Mapped[str] = mapped_column(String(24), nullable=False, default="prepared")
    created_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    creator_username: Mapped[str] = mapped_column(String(80), nullable=False, default="system-admin")
    merkle_registry_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("assignment_registries.id", ondelete="SET NULL"), nullable=True
    )
    merkle_leaf_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    merkle_root: Mapped[str | None] = mapped_column(String(64), nullable=True)
    merkle_registered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    release_request_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("release_requests.id", ondelete="SET NULL"), nullable=True
    )
    authorized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    exam: Mapped[Exam] = relationship("Exam", back_populates="papers")
    job: Mapped[GenerationJob] = relationship("GenerationJob", back_populates="papers")
    centre: Mapped[Centre] = relationship("Centre", back_populates="papers")
    paper_questions: Mapped[list["PaperQuestion"]] = relationship(
        "PaperQuestion",
        back_populates="paper",
        order_by="PaperQuestion.position",
        cascade="all, delete-orphan",
    )
    encrypted_packages: Mapped[list["EncryptedPackage"]] = relationship(
        "EncryptedPackage",
        back_populates="paper",
        order_by="EncryptedPackage.package_version.desc()",
        cascade="all, delete-orphan",
    )


class PaperQuestion(Base):
    __tablename__ = "paper_questions"
    __table_args__ = (
        UniqueConstraint("paper_id", "question_id", name="uq_paper_questions_paper_question"),
        UniqueConstraint("paper_id", "position", name="uq_paper_questions_paper_position"),
        CheckConstraint("position >= 1", name="ck_paper_questions_position_pos"),
        CheckConstraint("marks > 0", name="ck_paper_questions_marks_pos"),
        Index("ix_paper_questions_question_id", "question_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    paper_id: Mapped[int] = mapped_column(Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False)
    question_id: Mapped[int] = mapped_column(Integer, ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    marks: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    paper: Mapped[Paper] = relationship("Paper", back_populates="paper_questions")
    question: Mapped[Question] = relationship("Question", back_populates="paper_links")


class EncryptedPackage(Base):
    __tablename__ = "encrypted_packages"
    __table_args__ = (
        UniqueConstraint("paper_id", "package_version", name="uq_encrypted_packages_paper_version"),
        CheckConstraint("package_version >= 1", name="ck_encrypted_packages_version_pos"),
        CheckConstraint(
            "encryption_status IN ('encrypted', 'failed')",
            name="ck_encrypted_packages_enc_status",
        ),
        CheckConstraint(
            "signature_status IN ('verified', 'invalid', 'unverified')",
            name="ck_encrypted_packages_sig_status",
        ),
        CheckConstraint(
            "integrity_status IN ('verified', 'failed', 'unverified')",
            name="ck_encrypted_packages_int_status",
        ),
        CheckConstraint(
            "release_status IN ('locked')",
            name="ck_encrypted_packages_release_locked",
        ),
        Index("ix_encrypted_packages_exam_centre", "exam_id", "centre_id"),
        Index("ix_encrypted_packages_paper", "paper_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    paper_id: Mapped[int] = mapped_column(Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    centre_id: Mapped[int] = mapped_column(Integer, ForeignKey("centres.id", ondelete="RESTRICT"), nullable=False)
    package_code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    package_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    manifest_version: Mapped[str] = mapped_column(String(16), nullable=False, default="1.0")
    algorithm: Mapped[str] = mapped_column(String(32), nullable=False, default="AES-256-GCM")
    kdf_algorithm: Mapped[str] = mapped_column(String(32), nullable=False, default="HKDF-SHA256")
    signature_algorithm: Mapped[str] = mapped_column(String(32), nullable=False, default="Ed25519")
    signing_key_id: Mapped[str] = mapped_column(String(64), nullable=False)
    question_set_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    encrypted_questions_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    encrypted_answer_key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    package_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    questions_nonce_b64: Mapped[str] = mapped_column(String(32), nullable=False)
    answer_key_nonce_b64: Mapped[str] = mapped_column(String(32), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    manifest_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    manifest_signature_b64: Mapped[str] = mapped_column(Text, nullable=False)
    encryption_status: Mapped[str] = mapped_column(String(32), nullable=False, default="encrypted")
    signature_status: Mapped[str] = mapped_column(String(32), nullable=False, default="verified")
    integrity_status: Mapped[str] = mapped_column(String(32), nullable=False, default="verified")
    release_status: Mapped[str] = mapped_column(String(32), nullable=False, default="locked")
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    paper: Mapped[Paper] = relationship("Paper", back_populates="encrypted_packages")
    exam: Mapped[Exam] = relationship("Exam")
    centre: Mapped[Centre] = relationship("Centre")
    audit_logs: Mapped[list["PackageAuditLog"]] = relationship(
        "PackageAuditLog",
        back_populates="package",
        order_by="PackageAuditLog.created_at.desc()",
        cascade="all, delete-orphan",
    )


class PackageAuditLog(Base):
    __tablename__ = "package_audit_logs"
    __table_args__ = (
        CheckConstraint("outcome IN ('success', 'failure')", name="ck_pkg_audit_outcome"),
        Index("ix_pkg_audit_package_created", "package_id", "created_at"),
        Index("ix_pkg_audit_exam_centre", "exam_id", "centre_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    package_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("encrypted_packages.id", ondelete="CASCADE"), nullable=True
    )
    paper_id: Mapped[int] = mapped_column(Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    centre_id: Mapped[int] = mapped_column(Integer, ForeignKey("centres.id", ondelete="RESTRICT"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    outcome: Mapped[str] = mapped_column(String(24), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    package: Mapped[EncryptedPackage | None] = relationship("EncryptedPackage", back_populates="audit_logs")


class AssignmentRegistry(Base):
    __tablename__ = "assignment_registries"
    __table_args__ = (
        UniqueConstraint("exam_id", "registry_version", name="uq_assignment_registries_exam_version"),
        CheckConstraint("registry_version >= 1", name="ck_assignment_registries_version_pos"),
        CheckConstraint("leaf_count >= 1", name="ck_assignment_registries_leaf_count_pos"),
        CheckConstraint("status IN ('committed', 'superseded')", name="ck_assignment_registries_status"),
        Index("ix_assignment_registries_exam_version", "exam_id", "registry_version"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    registry_code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    job_id: Mapped[int] = mapped_column(Integer, ForeignKey("generation_jobs.id", ondelete="CASCADE"), nullable=False)
    registry_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    merkle_root: Mapped[str] = mapped_column(String(64), nullable=False)
    leaf_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="committed")
    previous_registry_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("assignment_registries.id", ondelete="RESTRICT"), nullable=True
    )
    correction_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    initiated_by: Mapped[str] = mapped_column(String(120), nullable=False, default="system-custodian")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    exam: Mapped[Exam] = relationship("Exam")
    job: Mapped[GenerationJob] = relationship("GenerationJob")
    previous_registry: Mapped["AssignmentRegistry | None"] = relationship(
        "AssignmentRegistry", remote_side=[id]
    )
    leaves: Mapped[list["AssignmentRegistryLeaf"]] = relationship(
        "AssignmentRegistryLeaf",
        back_populates="assignment_registry",
        order_by="AssignmentRegistryLeaf.leaf_index",
        cascade="all, delete-orphan",
    )
    commitment: Mapped["AssignmentRegistryCommitment | None"] = relationship(
        "AssignmentRegistryCommitment",
        back_populates="assignment_registry",
        uselist=False,
        cascade="all, delete-orphan",
    )


class AssignmentRegistryLeaf(Base):
    __tablename__ = "assignment_registry_leaves"
    __table_args__ = (
        UniqueConstraint("registry_id", "leaf_index", name="uq_registry_leaves_index"),
        UniqueConstraint("registry_id", "centre_id", name="uq_registry_leaves_centre"),
        UniqueConstraint("registry_id", "leaf_hash", name="uq_registry_leaves_hash"),
        CheckConstraint("leaf_index >= 0", name="ck_registry_leaves_index_non_neg"),
        Index("ix_registry_leaves_registry_centre", "registry_id", "centre_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    registry_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("assignment_registries.id", ondelete="CASCADE"), nullable=False
    )
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    centre_id: Mapped[int] = mapped_column(Integer, ForeignKey("centres.id", ondelete="RESTRICT"), nullable=False)
    paper_id: Mapped[int] = mapped_column(Integer, ForeignKey("papers.id", ondelete="RESTRICT"), nullable=False)
    package_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("encrypted_packages.id", ondelete="RESTRICT"), nullable=False
    )
    package_version: Mapped[int] = mapped_column(Integer, nullable=False)
    question_set_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    encrypted_package_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    canonical_record: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    leaf_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    leaf_index: Mapped[int] = mapped_column(Integer, nullable=False)

    assignment_registry: Mapped[AssignmentRegistry] = relationship("AssignmentRegistry", back_populates="leaves")
    centre: Mapped[Centre] = relationship("Centre")


class AssignmentRegistryCommitment(Base):
    __tablename__ = "assignment_registry_commitments"
    __table_args__ = (
        CheckConstraint(
            "verification_status IN ('verified', 'invalid', 'tampered')",
            name="ck_registry_commitments_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    registry_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("assignment_registries.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    signing_key_id: Mapped[str] = mapped_column(String(64), nullable=False)
    signature_algorithm: Mapped[str] = mapped_column(String(32), nullable=False, default="Ed25519")
    signature_b64: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_commitment: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    commitment_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    archive_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, default="verified")
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    assignment_registry: Mapped[AssignmentRegistry] = relationship("AssignmentRegistry", back_populates="commitment")


class Trustee(Base):
    __tablename__ = "trustees"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'revoked')", name="ck_trustees_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    key_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    public_key_pem: Mapped[str] = mapped_column(Text, nullable=False)
    api_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    mfa_status: Mapped[str] = mapped_column(String(32), nullable=False, default="totp_enrolled")
    last_authenticated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    approvals: Mapped[list["TrusteeApproval"]] = relationship("TrusteeApproval", back_populates="trustee")
    rejections: Mapped[list["TrusteeRejection"]] = relationship("TrusteeRejection", back_populates="trustee")


class ReleaseRequest(Base):
    __tablename__ = "release_requests"
    __table_args__ = (
        CheckConstraint(
            "release_scope IN ('all_centres', 'online_only', 'offline_only', 'single_centre')",
            name="ck_release_requests_scope",
        ),
        CheckConstraint(
            "status IN ('pending', 'authorized', 'rejected', 'expired', 'revoked')",
            name="ck_release_requests_status",
        ),
        CheckConstraint("quorum_required >= 3", name="ck_release_requests_quorum"),
        Index("ix_release_requests_exam", "exam_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    registry_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("assignment_registries.id", ondelete="RESTRICT"), nullable=False
    )
    registry_version: Mapped[int] = mapped_column(Integer, nullable=False)
    merkle_root: Mapped[str] = mapped_column(String(64), nullable=False)
    release_scope: Mapped[str] = mapped_column(String(24), nullable=False, default="all_centres")
    target_centre_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("centres.id", ondelete="RESTRICT"), nullable=True
    )
    quorum_required: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    initiated_by: Mapped[str] = mapped_column(String(120), nullable=False, default="examination-controller")
    revoked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    exam: Mapped[Exam] = relationship("Exam")
    assignment_registry: Mapped[AssignmentRegistry] = relationship("AssignmentRegistry")
    target_centre: Mapped[Centre | None] = relationship("Centre")
    approvals: Mapped[list["TrusteeApproval"]] = relationship(
        "TrusteeApproval",
        back_populates="release_request",
        order_by="TrusteeApproval.approved_at.asc()",
        cascade="all, delete-orphan",
    )
    rejections: Mapped[list["TrusteeRejection"]] = relationship(
        "TrusteeRejection",
        back_populates="release_request",
        order_by="TrusteeRejection.rejected_at.asc()",
        cascade="all, delete-orphan",
    )
    certificate: Mapped["ReleaseCertificate | None"] = relationship(
        "ReleaseCertificate",
        back_populates="release_request",
        uselist=False,
        cascade="all, delete-orphan",
    )


class TrusteeApproval(Base):
    __tablename__ = "trustee_approvals"
    __table_args__ = (
        UniqueConstraint("release_request_id", "trustee_id", name="uq_trustee_approvals_req_trustee"),
        UniqueConstraint("approval_nonce", name="uq_trustee_approvals_nonce"),
        Index("ix_trustee_approvals_req", "release_request_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    release_request_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("release_requests.id", ondelete="CASCADE"), nullable=False
    )
    trustee_id: Mapped[int] = mapped_column(Integer, ForeignKey("trustees.id", ondelete="RESTRICT"), nullable=False)
    key_id: Mapped[str] = mapped_column(String(64), nullable=False)
    approval_nonce: Mapped[str] = mapped_column(String(64), nullable=False)
    canonical_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    signature_b64: Mapped[str] = mapped_column(Text, nullable=False)
    signature_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    release_request: Mapped[ReleaseRequest] = relationship("ReleaseRequest", back_populates="approvals")
    trustee: Mapped[Trustee] = relationship("Trustee", back_populates="approvals")


class TrusteeRejection(Base):
    __tablename__ = "trustee_rejections"
    __table_args__ = (
        UniqueConstraint("release_request_id", "trustee_id", name="uq_trustee_rejections_req_trustee"),
        UniqueConstraint("rejection_nonce", name="uq_trustee_rejections_nonce"),
        CheckConstraint("length(trim(reason)) >= 3", name="ck_trustee_rejections_reason_non_empty"),
        Index("ix_trustee_rejections_req", "release_request_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    release_request_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("release_requests.id", ondelete="CASCADE"), nullable=False
    )
    trustee_id: Mapped[int] = mapped_column(Integer, ForeignKey("trustees.id", ondelete="RESTRICT"), nullable=False)
    key_id: Mapped[str] = mapped_column(String(64), nullable=False)
    rejection_nonce: Mapped[str] = mapped_column(String(64), nullable=False)
    canonical_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    signature_b64: Mapped[str] = mapped_column(Text, nullable=False)
    signature_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    rejected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    release_request: Mapped[ReleaseRequest] = relationship("ReleaseRequest", back_populates="rejections")
    trustee: Mapped[Trustee] = relationship("Trustee", back_populates="rejections")


class ReleaseCertificate(Base):
    __tablename__ = "release_certificates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    release_request_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("release_requests.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    certificate_code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    registry_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("assignment_registries.id", ondelete="RESTRICT"), nullable=False
    )
    registry_version: Mapped[int] = mapped_column(Integer, nullable=False)
    merkle_root: Mapped[str] = mapped_column(String(64), nullable=False)
    approval_count: Mapped[int] = mapped_column(Integer, nullable=False)
    trustee_approval_ids: Mapped[list[int]] = mapped_column(JSONB, nullable=False)
    canonical_certificate: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    certificate_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    authority_key_id: Mapped[str] = mapped_column(String(64), nullable=False)
    authority_signature_b64: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    release_request: Mapped[ReleaseRequest] = relationship("ReleaseRequest", back_populates="certificate")


class CentreKeyEnvelope(Base):
    __tablename__ = "centre_key_envelopes"
    __table_args__ = (
        UniqueConstraint("package_id", "registry_id", name="uq_centre_key_envelopes_pkg_reg"),
        Index("ix_centre_key_envelopes_exam_centre", "exam_id", "centre_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    centre_id: Mapped[int] = mapped_column(Integer, ForeignKey("centres.id", ondelete="RESTRICT"), nullable=False)
    paper_id: Mapped[int] = mapped_column(Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False)
    package_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("encrypted_packages.id", ondelete="CASCADE"), nullable=False
    )
    registry_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("assignment_registries.id", ondelete="RESTRICT"), nullable=False
    )
    recipient_key_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    ephemeral_public_key_b64: Mapped[str] = mapped_column(String(64), nullable=False)
    wrap_nonce_b64: Mapped[str] = mapped_column(String(32), nullable=False)
    wrapped_key_ciphertext_b64: Mapped[str] = mapped_column(String(128), nullable=False)
    wrapped_key_tag_b64: Mapped[str] = mapped_column(String(32), nullable=False)
    binding_aad: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    envelope_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ReleaseToken(Base):
    __tablename__ = "release_tokens"
    __table_args__ = (
        UniqueConstraint("release_request_id", "centre_id", name="uq_release_tokens_req_centre"),
        UniqueConstraint("token_nonce_hex", name="uq_release_tokens_nonce"),
        CheckConstraint("token_byte_length <= 200", name="ck_release_tokens_max_200_bytes"),
        CheckConstraint("status IN ('issued', 'consumed', 'revoked')", name="ck_release_tokens_status"),
        Index("ix_release_tokens_req_centre", "release_request_id", "centre_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    certificate_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("release_certificates.id", ondelete="CASCADE"), nullable=False
    )
    release_request_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("release_requests.id", ondelete="CASCADE"), nullable=False
    )
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    centre_id: Mapped[int] = mapped_column(Integer, ForeignKey("centres.id", ondelete="RESTRICT"), nullable=False)
    package_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("encrypted_packages.id", ondelete="CASCADE"), nullable=False
    )
    registry_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("assignment_registries.id", ondelete="RESTRICT"), nullable=False
    )
    token_nonce_hex: Mapped[str] = mapped_column(String(64), nullable=False)
    token_byte_length: Mapped[int] = mapped_column(Integer, nullable=False)
    token_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    token_b64: Mapped[str] = mapped_column(Text, nullable=False)
    issuer_key_id: Mapped[str] = mapped_column(String(64), nullable=False)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="issued")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class TokenReplayRecord(Base):
    __tablename__ = "token_replay_records"
    __table_args__ = (
        UniqueConstraint("token_nonce_hex", name="uq_token_replay_nonce"),
        Index("ix_token_replay_centre", "centre_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_nonce_hex: Mapped[str] = mapped_column(String(64), nullable=False)
    centre_id: Mapped[int] = mapped_column(Integer, ForeignKey("centres.id", ondelete="RESTRICT"), nullable=False)
    token_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("release_tokens.id", ondelete="SET NULL"), nullable=True
    )
    consumed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class CentreReleaseEvent(Base):
    __tablename__ = "centre_release_events"
    __table_args__ = (
        CheckConstraint("mode IN ('central', 'online', 'offline')", name="ck_centre_release_events_mode"),
        CheckConstraint("outcome IN ('success', 'failure')", name="ck_centre_release_events_outcome"),
        Index("ix_centre_release_events_centre_created", "centre_id", "created_at"),
        Index("ix_centre_release_events_req", "release_request_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    exam_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=True)
    centre_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("centres.id", ondelete="RESTRICT"), nullable=True
    )
    release_request_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("release_requests.id", ondelete="CASCADE"), nullable=True
    )
    package_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("encrypted_packages.id", ondelete="SET NULL"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


# --- Multi-Portal Authentication & RBAC Hierarchy ---

class Role(Base):
    __tablename__ = "roles"
    __table_args__ = (
        CheckConstraint(
            "code IN ('SUPER_ADMIN', 'EXAM_TRUSTEE', 'SETTER', 'CENTRE_ADMIN', 'INVIGILATOR', 'STUDENT', 'INVESTIGATOR')",
            name="ck_roles_code",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    portal_prefix: Mapped[str] = mapped_column(String(32), nullable=False)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class Permission(Base):
    __tablename__ = "permissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    resource: Mapped[str] = mapped_column(String(48), nullable=False)
    action: Mapped[str] = mapped_column(String(48), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class RolePermission(Base):
    __tablename__ = "role_permissions"
    __table_args__ = (
        UniqueConstraint("role_id", "permission_id", name="uq_role_permissions_pair"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    role_id: Mapped[int] = mapped_column(Integer, ForeignKey("roles.id", ondelete="CASCADE"), nullable=False)
    permission_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("permissions.id", ondelete="CASCADE"), nullable=False
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'suspended')", name="ck_users_status"),
        CheckConstraint(
            "role_code IN ('SUPER_ADMIN', 'EXAM_TRUSTEE', 'SETTER', 'CENTRE_ADMIN', 'INVIGILATOR', 'STUDENT', 'INVESTIGATOR')",
            name="ck_users_role_code",
        ),
        Index("ix_users_role_status", "role_code", "status"),
        Index("ix_users_centre", "centre_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(180), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(140), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    duress_pin_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role_id: Mapped[int] = mapped_column(Integer, ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False)
    role_code: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    mfa_secret_b32: Mapped[str | None] = mapped_column(String(64), nullable=True)
    centre_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("centres.id", ondelete="SET NULL"), nullable=True
    )
    setter_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("setters.id", ondelete="SET NULL"), nullable=True
    )
    trustee_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("trustees.id", ondelete="SET NULL"), nullable=True
    )
    must_reset_password: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class UserPermission(Base):
    __tablename__ = "user_permissions"
    __table_args__ = (
        UniqueConstraint("user_id", "permission_id", name="uq_user_permissions_pair"),
        CheckConstraint("effect IN ('allow', 'deny')", name="ck_user_permissions_effect"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    permission_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("permissions.id", ondelete="CASCADE"), nullable=False
    )
    effect: Mapped[str] = mapped_column(String(16), nullable=False, default="allow")
    granted_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class UserSession(Base):
    __tablename__ = "user_sessions"
    __table_args__ = (
        Index("ix_user_sessions_user_active", "user_id", "is_revoked", "expires_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id_hex: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role_code: Mapped[str] = mapped_column(String(32), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mfa_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_revoked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    requested_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class Invigilator(Base):
    __tablename__ = "invigilators"
    __table_args__ = (
        Index("ix_invigilators_centre", "centre_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    centre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False
    )
    full_name: Mapped[str] = mapped_column(String(140), nullable=False)
    email: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    assigned_room: Mapped[str] = mapped_column(String(64), nullable=False, default="HALL-A")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class Student(Base):
    __tablename__ = "students"
    __table_args__ = (
        Index("ix_students_centre", "centre_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    candidate_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    roll_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    centre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False
    )
    full_name: Mapped[str] = mapped_column(String(140), nullable=False)
    email: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class CentreDevice(Base):
    __tablename__ = "centre_devices"
    __table_args__ = (
        CheckConstraint(
            "device_type IN ('local_server', 'proctor_terminal', 'student_workstation')",
            name="ck_centre_devices_type",
        ),
        CheckConstraint(
            "status IN ('online', 'offline', 'maintenance')",
            name="ck_centre_devices_status",
        ),
        Index("ix_centre_devices_centre", "centre_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    centre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False
    )
    device_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    device_type: Mapped[str] = mapped_column(String(32), nullable=False, default="local_server")
    hostname: Mapped[str] = mapped_column(String(120), nullable=False)
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="online")
    last_heartbeat_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ExamSession(Base):
    __tablename__ = "exam_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('scheduled', 'live', 'paused', 'completed', 'locked')",
            name="ck_exam_sessions_status",
        ),
        Index("ix_exam_sessions_centre_exam", "centre_id", "exam_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    centre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False
    )
    paper_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("papers.id", ondelete="SET NULL"), nullable=True
    )
    invigilator_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("invigilators.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    room_code: Mapped[str] = mapped_column(String(48), nullable=False, default="HALL-A")
    scheduled_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scheduled_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="live")
    instructions: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="Answer all 90 questions independently. All responses auto-save to PostgreSQL.",
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ExaminationAssignment(Base):
    __tablename__ = "examination_assignments"
    __table_args__ = (
        UniqueConstraint("session_id", "student_id", name="uq_exam_assign_session_student"),
        CheckConstraint(
            "attendance_status IN ('pending', 'present', 'absent', 'flagged')",
            name="ck_exam_assign_attendance",
        ),
        CheckConstraint(
            "submission_status IN ('not_started', 'in_progress', 'submitted', 'expired')",
            name="ck_exam_assign_submission",
        ),
        Index("ix_exam_assign_student", "student_id"),
        Index("ix_exam_assign_centre_session", "centre_id", "session_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    session_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("exam_sessions.id", ondelete="CASCADE"), nullable=False
    )
    centre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False
    )
    student_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    paper_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("papers.id", ondelete="SET NULL"), nullable=True
    )
    paper_version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    seat_number: Mapped[str] = mapped_column(String(24), nullable=False, default="S-001")
    attendance_status: Mapped[str] = mapped_column(String(24), nullable=False, default="present")
    submission_status: Mapped[str] = mapped_column(String(24), nullable=False, default="not_started")
    responses_json: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False, default=dict)
    question_timings_json: Mapped[dict[str, float]] = mapped_column(JSONB, nullable=False, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint("severity IN ('low', 'medium', 'high', 'critical')", name="ck_incidents_severity"),
        CheckConstraint("status IN ('open', 'acknowledged', 'resolved')", name="ck_incidents_status"),
        Index("ix_incidents_centre_created", "centre_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    centre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("exam_sessions.id", ondelete="SET NULL"), nullable=True
    )
    student_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("students.id", ondelete="SET NULL"), nullable=True
    )
    reported_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    category: Mapped[str] = mapped_column(String(48), nullable=False, default="proctor_alert")
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint("outcome IN ('success', 'denied', 'error')", name="ck_audit_logs_outcome"),
        Index("ix_audit_logs_actor_created", "actor_user_id", "created_at"),
        Index("ix_audit_logs_centre_created", "centre_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_username: Mapped[str] = mapped_column(String(80), nullable=False, default="anonymous")
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False, default="ANONYMOUS")
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(48), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    centre_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("centres.id", ondelete="SET NULL"), nullable=True
    )
    outcome: Mapped[str] = mapped_column(String(16), nullable=False, default="success")
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class GenerationOutbox(Base):
    __tablename__ = "generation_outbox"
    __table_args__ = (
        UniqueConstraint("job_id", "event_type", name="uq_generation_outbox_job_event"),
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_generation_outbox_status",
        ),
        Index("ix_generation_outbox_status_created", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int] = mapped_column(Integer, ForeignKey("generation_jobs.id", ondelete="CASCADE"), nullable=False)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False, default="PAPER_BATCH_CREATED")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class ExamResultPublication(Base):
    __tablename__ = "exam_result_publications"
    __table_args__ = (
        CheckConstraint(
            "publication_status IN ('unpublished', 'published')",
            name="ck_exam_result_pub_status",
        ),
        CheckConstraint(
            "review_policy IN ('full_review', 'scores_only')",
            name="ck_exam_result_review_policy",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    exam_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("exams.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    publication_status: Mapped[str] = mapped_column(String(24), nullable=False, default="unpublished")
    review_policy: Mapped[str] = mapped_column(String(24), nullable=False, default="full_review")
    published_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    published_by_username: Mapped[str | None] = mapped_column(String(80), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_correction_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_correction_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class StudentExamResult(Base):
    __tablename__ = "student_exam_results"
    __table_args__ = (
        CheckConstraint(
            "evaluation_status IN ('evaluated', 're_evaluated')",
            name="ck_student_exam_result_status",
        ),
        Index("ix_student_exam_results_exam", "exam_id"),
        Index("ix_student_exam_results_student", "student_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    assignment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("examination_assignments.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    student_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    centre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False
    )
    paper_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("papers.id", ondelete="SET NULL"), nullable=True
    )
    evaluation_status: Mapped[str] = mapped_column(String(24), nullable=False, default="evaluated")
    marks_obtained: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    maximum_marks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_questions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    correct_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    incorrect_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unanswered_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    topic_breakdown_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    question_breakdown_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    evaluated_by_username: Mapped[str] = mapped_column(String(80), nullable=False, default="system-admin")
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    correction_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    corrected_by_username: Mapped[str | None] = mapped_column(String(80), nullable=True)
    corrected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class SecurityDevice(Base):
    __tablename__ = "security_devices"
    __table_args__ = (
        CheckConstraint(
            "registration_status IN ('active', 'suspended', 'revoked')",
            name="ck_security_devices_reg_status",
        ),
        CheckConstraint(
            "health_status IN ('healthy', 'degraded', 'offline', 'tampered', 'flagged')",
            name="ck_security_devices_health",
        ),
        Index("ix_security_devices_centre", "centre_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_uid: Mapped[str] = mapped_column(String(36), unique=True, nullable=False, index=True)
    centre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False
    )
    centre_device_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("centre_devices.id", ondelete="SET NULL"), nullable=True
    )
    device_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    hostname: Mapped[str] = mapped_column(String(120), nullable=False)
    os_platform: Mapped[str] = mapped_column(String(48), nullable=False, default="unknown")
    agent_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")
    service_identity: Mapped[str] = mapped_column(String(120), nullable=False, default="sentinel-agent")
    public_key_pem: Mapped[str] = mapped_column(Text, nullable=False)
    key_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    registration_status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    health_status: Mapped[str] = mapped_column(String(24), nullable=False, default="healthy")
    flagged_for_investigation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    flag_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    quarantined: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    quarantine_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    quarantined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    quarantined_by_username: Mapped[str | None] = mapped_column(String(80), nullable=True)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_event_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_sequence_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    buffered_backlog_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    audit_capability_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class SecurityIncident(Base):
    __tablename__ = "security_incidents"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')",
            name="ck_security_incidents_severity",
        ),
        CheckConstraint(
            "escalation_label IN ('warning_1', 'warning_2', 'critical_escalation', 'confirmed_compromise')",
            name="ck_security_incidents_escalation_label",
        ),
        CheckConstraint(
            "status IN ('open', 'investigating', 'contained', 'resolved', 'false_positive')",
            name="ck_security_incidents_status",
        ),
        Index("ix_security_incidents_centre_status", "centre_id", "status"),
        Index("ix_security_incidents_severity_created", "severity", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_uid: Mapped[str] = mapped_column(String(36), unique=True, nullable=False, index=True)
    incident_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    centre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False
    )
    device_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("security_devices.id", ondelete="SET NULL"), nullable=True
    )
    paper_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("papers.id", ondelete="SET NULL"), nullable=True
    )
    paper_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    exam_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("exams.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    escalation_level: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    escalation_label: Mapped[str] = mapped_column(String(48), nullable=False, default="warning_1")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    event_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    flagged_centre: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    confirmed_compromise: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    assigned_to_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    investigation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class SecurityEvent(Base):
    __tablename__ = "security_events"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('info', 'low', 'medium', 'high', 'critical')",
            name="ck_security_events_severity",
        ),
        CheckConstraint(
            "classification IN ('suspicious', 'confirmed_compromise', 'benign_system', 'operational')",
            name="ck_security_events_classification",
        ),
        CheckConstraint(
            "escalation_stage IN ('none', 'warning_1', 'warning_2', 'critical_escalation', 'confirmed_compromise')",
            name="ck_security_events_escalation_stage",
        ),
        CheckConstraint(
            "synchronization_status IN ('synced', 'buffered_reconciled', 'verified')",
            name="ck_security_events_sync_status",
        ),
        UniqueConstraint("device_id", "sequence_number", name="uq_security_events_device_seq"),
        Index("ix_security_events_centre_ts", "centre_id", "timestamp"),
        Index("ix_security_events_device_ts", "device_id", "timestamp"),
        Index("ix_security_events_severity_ts", "severity", "timestamp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False, index=True)
    centre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False
    )
    device_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("security_devices.id", ondelete="CASCADE"), nullable=False
    )
    incident_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("security_incidents.id", ondelete="SET NULL"), nullable=True
    )
    paper_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("papers.id", ondelete="SET NULL"), nullable=True
    )
    paper_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    exam_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("exams.id", ondelete="SET NULL"), nullable=True
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    classification: Mapped[str] = mapped_column(String(32), nullable=False, default="suspicious")
    escalation_stage: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    actor_identity: Mapped[str] = mapped_column(String(120), nullable=False, default="unknown")
    process_identity: Mapped[str] = mapped_column(String(200), nullable=False, default="unknown")
    file_path_redacted: Mapped[str | None] = mapped_column(String(260), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    evidence_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    previous_event_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    chain_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    synchronization_status: Mapped[str] = mapped_column(String(24), nullable=False, default="synced")
    sync_batch_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class SecurityIncidentAction(Base):
    __tablename__ = "security_incident_actions"
    __table_args__ = (
        Index("ix_security_incident_actions_inc", "incident_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("security_incidents.id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_username: Mapped[str] = mapped_column(String(80), nullable=False)
    action_type: Mapped[str] = mapped_column(String(48), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class SecurityEventSync(Base):
    __tablename__ = "security_event_syncs"
    __table_args__ = (
        Index("ix_security_event_syncs_device_ts", "device_id", "synced_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sync_batch_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    centre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False
    )
    device_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("security_devices.id", ondelete="CASCADE"), nullable=False
    )
    submitted_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    accepted_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    chain_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sync_status: Mapped[str] = mapped_column(String(24), nullable=False, default="completed")
    details_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class SecurityAgentNonce(Base):
    __tablename__ = "security_agent_nonces"
    __table_args__ = (
        UniqueConstraint("device_id", "nonce", name="uq_security_agent_nonce"),
        Index("ix_security_agent_nonces_expires", "expires_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("security_devices.id", ondelete="CASCADE"), nullable=False
    )
    nonce: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class PaperVersion(Base):
    __tablename__ = "paper_versions"
    __table_args__ = (
        UniqueConstraint("paper_id", "version_number", name="uq_paper_versions_paper_num"),
        CheckConstraint("version_number >= 1", name="ck_paper_versions_num_pos"),
        CheckConstraint(
            "status IN ('prepared', 'encrypted', 'released', 'active', 'flagged', 'revoked', 'superseded')",
            name="ck_paper_versions_status",
        ),
        Index("ix_paper_versions_exam_centre", "exam_id", "centre_id"),
        Index("ix_paper_versions_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    paper_id: Mapped[int] = mapped_column(Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    centre_id: Mapped[int] = mapped_column(Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False)
    package_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("encrypted_packages.id", ondelete="SET NULL"), nullable=True
    )
    parent_version_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("paper_versions.id", ondelete="SET NULL"), nullable=True
    )
    regeneration_job_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("regeneration_jobs.id", name="fk_paper_versions_regen_job_id", ondelete="SET NULL", use_alter=True),
        nullable=True,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    version_code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="prepared")
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    question_set_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    easy_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    medium_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    hard_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_setter_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    distinct_setters: Mapped[int | None] = mapped_column(Integer, nullable=True)
    overlap_with_parent: Mapped[int | None] = mapped_column(Integer, nullable=True)
    forensic_package_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prepared_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    encrypted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    flagged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revocation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    revoked_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    revoked_by_username: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class ContainmentRequest(Base):
    __tablename__ = "containment_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_approval', 'approved', 'rejected', 'executed')",
            name="ck_containment_requests_status",
        ),
        CheckConstraint(
            "trigger_classification IN ('confirmed_compromise', 'manual_super_admin_escalation', 'forensic_review')",
            name="ck_containment_requests_trigger",
        ),
        Index("ix_containment_requests_centre_status", "centre_id", "status"),
        Index("ix_containment_requests_paper", "paper_id", "paper_version"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_uid: Mapped[str] = mapped_column(String(36), unique=True, nullable=False, index=True)
    request_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)
    incident_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("security_incidents.id", ondelete="SET NULL"), nullable=True
    )
    centre_id: Mapped[int] = mapped_column(Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False)
    device_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("security_devices.id", ondelete="SET NULL"), nullable=True
    )
    exam_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("exams.id", ondelete="SET NULL"), nullable=True)
    paper_id: Mapped[int] = mapped_column(Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False)
    paper_version_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("paper_versions.id", ondelete="CASCADE"), nullable=False
    )
    paper_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    trigger_classification: Mapped[str] = mapped_column(
        String(48), nullable=False, default="confirmed_compromise"
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending_approval")
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_event_ids_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    evidence_hashes_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    quarantine_device_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    quarantine_centre_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    initiated_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    initiated_by_username: Mapped[str] = mapped_column(String(80), nullable=False, default="ghost-sentinel-engine")
    approved_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_by_username: Mapped[str | None] = mapped_column(String(80), nullable=True)
    approval_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_by_username: Mapped[str | None] = mapped_column(String(80), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class ContainmentAction(Base):
    __tablename__ = "containment_actions"
    __table_args__ = (
        Index("ix_containment_actions_req_ts", "containment_request_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    containment_request_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("containment_requests.id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_username: Mapped[str] = mapped_column(String(80), nullable=False)
    action_type: Mapped[str] = mapped_column(String(48), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class QuarantineRecord(Base):
    __tablename__ = "quarantine_records"
    __table_args__ = (
        CheckConstraint("scope IN ('device', 'centre', 'paper_version')", name="ck_quarantine_records_scope"),
        CheckConstraint("status IN ('active', 'released')", name="ck_quarantine_records_status"),
        Index("ix_quarantine_records_centre_status", "centre_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    quarantine_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)
    scope: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    centre_id: Mapped[int] = mapped_column(Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False)
    device_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("security_devices.id", ondelete="SET NULL"), nullable=True
    )
    paper_version_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("paper_versions.id", ondelete="SET NULL"), nullable=True
    )
    containment_request_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("containment_requests.id", ondelete="SET NULL"), nullable=True
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    quarantined_by_username: Mapped[str] = mapped_column(String(80), nullable=False)
    quarantined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    released_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    released_by_username: Mapped[str | None] = mapped_column(String(80), nullable=True)
    release_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PaperVersionQuestion(Base):
    __tablename__ = "paper_version_questions"
    __table_args__ = (
        UniqueConstraint("paper_version_id", "question_id", name="uq_pvq_version_question"),
        UniqueConstraint("paper_version_id", "position", name="uq_pvq_version_position"),
        CheckConstraint("position >= 1", name="ck_pvq_position_pos"),
        CheckConstraint("marks > 0", name="ck_pvq_marks_pos"),
        Index("ix_pvq_paper_ver", "paper_id", "version_number"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    paper_version_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("paper_versions.id", ondelete="CASCADE"), nullable=False
    )
    paper_id: Mapped[int] = mapped_column(Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    question_id: Mapped[int] = mapped_column(Integer, ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    marks: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class RegenerationJob(Base):
    __tablename__ = "regeneration_jobs"
    __table_args__ = (
        CheckConstraint(
            "overall_status IN ("
            "'generation_pending', 'generated', 'awaiting_approval', 'approved', "
            "'distribution_pending', 'delivered', 'verification_pending', 'verified', "
            "'ready_for_activation', 'active', 'failed'"
            ")",
            name="ck_regen_jobs_overall_status",
        ),
        CheckConstraint(
            "generation_status IN ('pending', 'generated', 'failed')",
            name="ck_regen_jobs_gen_status",
        ),
        CheckConstraint(
            "approval_status IN ('not_started', 'awaiting_trustees', 'approved', 'rejected', 'invalidated')",
            name="ck_regen_jobs_approval_status",
        ),
        CheckConstraint(
            "delivery_status IN ('pending', 'distribution_pending', 'delivered', 'failed')",
            name="ck_regen_jobs_delivery_status",
        ),
        CheckConstraint(
            "verification_status IN ('pending', 'verification_pending', 'verified', 'failed')",
            name="ck_regen_jobs_verification_status",
        ),
        CheckConstraint(
            "activation_status IN ('pending', 'ready_for_activation', 'active', 'blocked')",
            name="ck_regen_jobs_activation_status",
        ),
        Index("ix_regen_jobs_centre_status", "centre_id", "overall_status"),
        Index("ix_regen_jobs_orig_paper", "original_paper_id", "original_version_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_uid: Mapped[str] = mapped_column(String(36), unique=True, nullable=False, index=True)
    job_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    centre_id: Mapped[int] = mapped_column(Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False)
    incident_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("security_incidents.id", ondelete="SET NULL"), nullable=True
    )
    containment_request_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("containment_requests.id", ondelete="SET NULL"), nullable=True
    )
    original_paper_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False
    )
    original_version_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("paper_versions.id", ondelete="CASCADE"), nullable=False
    )
    original_version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    replacement_version_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("paper_versions.id", ondelete="SET NULL"), nullable=True
    )
    replacement_version_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    replacement_package_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("encrypted_packages.id", ondelete="SET NULL"), nullable=True
    )
    replacement_registry_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("assignment_registries.id", ondelete="SET NULL"), nullable=True
    )
    replacement_release_request_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("release_requests.id", ondelete="SET NULL"), nullable=True
    )
    overall_status: Mapped[str] = mapped_column(String(32), nullable=False, default="generation_pending")
    generation_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    approval_status: Mapped[str] = mapped_column(String(24), nullable=False, default="not_started")
    delivery_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    activation_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    is_offline_centre: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    offline_contingency_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    offline_contingency_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    overlap_with_compromised_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    constraints_summary_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    approved_package_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_merkle_root: Mapped[str | None] = mapped_column(String(64), nullable=True)
    trustee_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    initiated_by_username: Mapped[str] = mapped_column(String(80), nullable=False, default="system-admin")
    activated_by_username: Mapped[str | None] = mapped_column(String(80), nullable=True)
    ack_device_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("security_devices.id", ondelete="SET NULL"), nullable=True
    )
    ack_nonce: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ack_signature_b64: Mapped[str | None] = mapped_column(Text, nullable=True)
    ack_payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class RegenerationAuditEvent(Base):
    __tablename__ = "regeneration_audit_events"
    __table_args__ = (
        Index("ix_regen_audit_job_ts", "regeneration_job_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    regeneration_job_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("regeneration_jobs.id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_username: Mapped[str] = mapped_column(String(80), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False, default="SYSTEM")
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


# ---------------------------------------------------------------------------
# Phase 4: GHOST FORENSICS — Cases, Immutable Evidence, Custody, Findings & Reports
# ---------------------------------------------------------------------------
class ForensicCase(Base):
    __tablename__ = "forensic_cases"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('medium', 'high', 'critical')",
            name="ck_forensic_cases_severity",
        ),
        CheckConstraint(
            "status IN ('open', 'under_investigation', 'awaiting_review', 'closed')",
            name="ck_forensic_cases_status",
        ),
        CheckConstraint(
            "trigger_source IN ('auto_compromise', 'auto_tamper', 'auto_containment', 'auto_critical_escalation', 'manual')",
            name="ck_forensic_cases_trigger_source",
        ),
        Index(
            "uq_forensic_cases_primary_incident",
            "incident_id",
            unique=True,
            postgresql_where=text(
                "incident_id IS NOT NULL AND allow_multiple_for_incident = false AND status <> 'closed'"
            ),
        ),
        Index("ix_forensic_cases_status", "status", "created_at"),
        Index("ix_forensic_cases_centre", "centre_id", "status"),
        Index("ix_forensic_cases_investigator", "assigned_investigator_user_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_uid: Mapped[str] = mapped_column(String(36), unique=True, nullable=False, index=True)
    case_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)
    incident_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("security_incidents.id", ondelete="SET NULL"), nullable=True
    )
    containment_request_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("containment_requests.id", ondelete="SET NULL"), nullable=True
    )
    exam_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("exams.id", ondelete="SET NULL"), nullable=True
    )
    centre_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("centres.id", ondelete="SET NULL"), nullable=True
    )
    paper_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("papers.id", ondelete="SET NULL"), nullable=True
    )
    paper_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="high")
    trigger_source: Mapped[str] = mapped_column(String(32), nullable=False, default="manual")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    allow_multiple_for_incident: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    assigned_investigator_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    assigned_investigator_username: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_by_username: Mapped[str] = mapped_column(String(80), nullable=False, default="system-forensics")
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_by_username: Mapped[str | None] = mapped_column(String(80), nullable=True)
    closure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    final_findings_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    integrity_warning: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    integrity_warning_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class ForensicEvidence(Base):
    __tablename__ = "forensic_evidence"
    __table_args__ = (
        CheckConstraint(
            "integrity_status IN ('verified', 'unverified', 'compromised')",
            name="ck_forensic_evidence_integrity_status",
        ),
        CheckConstraint(
            "preservation_status IN ('preserved', 'verified', 'unverified', 'compromised', 'missing_source')",
            name="ck_forensic_evidence_preservation_status",
        ),
        UniqueConstraint("case_id", "source_table", "source_record_id", name="uq_forensic_evidence_case_source"),
        Index("ix_forensic_evidence_case_cat", "case_id", "category"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    evidence_uid: Mapped[str] = mapped_column(String(36), unique=True, nullable=False, index=True)
    evidence_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)
    case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("forensic_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    source_system: Mapped[str] = mapped_column(String(48), nullable=False)
    source_table: Mapped[str] = mapped_column(String(64), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(64), nullable=False)
    original_snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    original_content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    evidence_integrity_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    collection_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    source_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    collector_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    collector_username: Mapped[str] = mapped_column(String(80), nullable=False, default="system-forensics")
    preservation_status: Mapped[str] = mapped_column(String(24), nullable=False, default="preserved")
    integrity_status: Mapped[str] = mapped_column(String(24), nullable=False, default="verified")
    sentinel_chain_verified: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class EvidenceCustodyEvent(Base):
    __tablename__ = "evidence_custody_events"
    __table_args__ = (
        CheckConstraint(
            "action IN ('collected', 'inspected', 'verified', 'exported', 'transferred', 'annotated_ref', 'flagged_compromised')",
            name="ck_evidence_custody_action",
        ),
        UniqueConstraint("evidence_id", "sequence_number", name="uq_evidence_custody_seq"),
        Index("ix_evidence_custody_case_ts", "case_id", "timestamp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    evidence_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("forensic_evidence.id", ondelete="CASCADE"), nullable=False, index=True
    )
    case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("forensic_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_username: Mapped[str] = mapped_column(String(80), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False, default="SYSTEM")
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    previous_custody_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    current_custody_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    signature_algorithm: Mapped[str | None] = mapped_column(String(24), nullable=True)
    signature_b64: Mapped[str | None] = mapped_column(Text, nullable=True)
    signing_key_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ForensicAnnotation(Base):
    __tablename__ = "forensic_annotations"
    __table_args__ = (
        Index("ix_forensic_annotations_evidence", "evidence_id", "version_number"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    annotation_uid: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("forensic_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("forensic_evidence.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    parent_annotation_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("forensic_annotations.id", ondelete="SET NULL"), nullable=True
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    author_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    author_username: Mapped[str] = mapped_column(String(80), nullable=False)
    author_role: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ForensicFinding(Base):
    __tablename__ = "forensic_findings"
    __table_args__ = (
        CheckConstraint(
            "confidence_level IN ('insufficient_evidence', 'low', 'moderate', 'high')",
            name="ck_forensic_findings_confidence",
        ),
        CheckConstraint(
            "review_status IN ('draft', 'submitted_for_review', 'verified', 'rejected')",
            name="ck_forensic_findings_review_status",
        ),
        Index("ix_forensic_findings_case", "case_id", "review_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    finding_uid: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    finding_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("forensic_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_evidence_ids_json: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list)
    contradicting_evidence_ids_json: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list)
    confidence_level: Mapped[str] = mapped_column(String(32), nullable=False, default="low")
    investigation_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    investigator_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    investigator_username: Mapped[str] = mapped_column(String(80), nullable=False)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    reviewed_by_username: Mapped[str | None] = mapped_column(String(80), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class ForensicReport(Base):
    __tablename__ = "forensic_reports"
    __table_args__ = (
        CheckConstraint(
            "review_status IN ('draft', 'under_review', 'finalized', 'superseded')",
            name="ck_forensic_reports_review_status",
        ),
        UniqueConstraint("case_id", "version_number", name="uq_forensic_reports_case_ver"),
        Index("ix_forensic_reports_case", "case_id", "version_number"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_uid: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    report_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("forensic_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    parent_report_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("forensic_reports.id", ondelete="SET NULL"), nullable=True
    )
    report_content_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    evidence_ids_json: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list)
    integrity_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    author_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    author_username: Mapped[str] = mapped_column(String(80), nullable=False)
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    reviewed_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_by_username: Mapped[str | None] = mapped_column(String(80), nullable=True)
    approved_by_username: Mapped[str | None] = mapped_column(String(80), nullable=True)
    finalization_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    amendment_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    report_created_at_anchor: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


# ---------------------------------------------------------------------------
# Stage 1: SMS-Based Offline Release Foundation (Kc provisioning & <=200B Capsules)
# ---------------------------------------------------------------------------
class CentreKeyProvisioning(Base):
    __tablename__ = "centre_key_provisioning"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'rotated', 'revoked')", name="ck_centre_kc_status"),
        UniqueConstraint("centre_id", "key_version", name="uq_centre_kc_version"),
        Index("ix_centre_kc_active", "centre_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    centre_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    kc_wrapped_b64: Mapped[str] = mapped_column(Text, nullable=False)
    kc_nonce_b64: Mapped[str] = mapped_column(String(32), nullable=False)
    kc_tag_b64: Mapped[str] = mapped_column(String(32), nullable=False)
    kc_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    tpm_backed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    keystore_type: Mapped[str] = mapped_column(String(48), nullable=False, default="platform_file_keystore")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    provisioned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SmsReleaseCapsule(Base):
    __tablename__ = "sms_release_capsules"
    __table_args__ = (
        CheckConstraint(
            "delivery_status IN ('pending', 'sent', 'failed', 'superseded', 'revoked')",
            name="ck_sms_capsule_delivery_status",
        ),
        CheckConstraint("capsule_byte_length <= 200", name="ck_sms_capsule_max_200b"),
        UniqueConstraint("exam_id", "centre_id", "paper_version", "epoch", name="uq_sms_capsule_epoch"),
        Index("ix_sms_capsule_exam_centre", "exam_id", "centre_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    capsule_uid: Mapped[str] = mapped_column(String(36), unique=True, nullable=False, index=True)
    capsule_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    centre_id: Mapped[int] = mapped_column(Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False)
    paper_id: Mapped[int] = mapped_column(Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False)
    paper_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    release_request_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("release_requests.id", ondelete="CASCADE"), nullable=False
    )
    epoch: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    package_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    capsule_sha256: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    capsule_nonce_sha256: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    capsule_byte_length: Mapped[int] = mapped_column(Integer, nullable=False)
    capsule_b64: Mapped[str] = mapped_column(Text, nullable=False)
    sms_segments_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    qr_payload: Mapped[str] = mapped_column(Text, nullable=False)
    provider_name: Mapped[str] = mapped_column(String(32), nullable=False, default="mock")
    recipient_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_message_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    delivery_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    centre_acknowledged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ack_device_uid: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


# ---------------------------------------------------------------------------
# Stage 2: Provable Paper Traceability & Pre-Committed Manifest Merkle Tree
# ---------------------------------------------------------------------------
class PaperManifestCommit(Base):
    __tablename__ = "paper_manifest_commits"
    __table_args__ = (
        CheckConstraint("commit_version >= 1", name="ck_manifest_commit_ver_pos"),
        CheckConstraint("leaf_count >= 1", name="ck_manifest_commit_leaf_pos"),
        UniqueConstraint("exam_id", "commit_version", name="uq_manifest_commit_exam_ver"),
        Index("ix_manifest_commits_exam", "exam_id", "commit_version"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    commit_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    job_id: Mapped[int] = mapped_column(Integer, ForeignKey("generation_jobs.id", ondelete="CASCADE"), nullable=False)
    commit_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    merkle_root: Mapped[str] = mapped_column(String(64), nullable=False)
    leaf_count: Mapped[int] = mapped_column(Integer, nullable=False)
    max_pairwise_overlap: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    mean_pairwise_overlap: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    signing_key_id: Mapped[str] = mapped_column(String(80), nullable=False)
    signature_b64: Mapped[str] = mapped_column(Text, nullable=False)
    external_anchor_ref: Mapped[str] = mapped_column(String(260), nullable=False)
    committed_by: Mapped[str] = mapped_column(String(120), nullable=False, default="system-custodian")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    leaves: Mapped[list["PaperManifestLeaf"]] = relationship(
        "PaperManifestLeaf",
        back_populates="commit",
        order_by="PaperManifestLeaf.leaf_index",
        cascade="all, delete-orphan",
    )


class PaperManifestLeaf(Base):
    __tablename__ = "paper_manifest_leaves"
    __table_args__ = (
        UniqueConstraint("commit_id", "centre_id", name="uq_manifest_leaf_commit_centre"),
        UniqueConstraint("commit_id", "leaf_index", name="uq_manifest_leaf_commit_idx"),
        Index("ix_manifest_leaves_commit", "commit_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    commit_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("paper_manifest_commits.id", ondelete="CASCADE"), nullable=False
    )
    paper_id: Mapped[int] = mapped_column(Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False)
    paper_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    centre_id: Mapped[int] = mapped_column(Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False)
    leaf_index: Mapped[int] = mapped_column(Integer, nullable=False)
    leaf_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    question_set_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    package_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ordered_question_ids_json: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list)
    manifest_record_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    commit: Mapped[PaperManifestCommit] = relationship("PaperManifestCommit", back_populates="leaves")


class LeakMatchReport(Base):
    __tablename__ = "leak_match_reports"
    __table_args__ = (
        CheckConstraint(
            "attribution_status IN ('unique_match', 'ambiguous_multiple', 'no_consistent_match', 'insufficient_questions')",
            name="ck_leak_match_attr_status",
        ),
        Index("ix_leak_match_exam_created", "exam_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    commit_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("paper_manifest_commits.id", ondelete="SET NULL"), nullable=True
    )
    input_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="text")
    raw_input_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    extracted_question_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    matched_question_ids_json: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list)
    unmatched_snippets_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    ranked_candidates_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    attribution_status: Mapped[str] = mapped_column(String(32), nullable=False, default="insufficient_questions")
    merkle_proof_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_username: Mapped[str] = mapped_column(String(80), nullable=False, default="custodian-admin")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


# ---------------------------------------------------------------------------
# Stage 3: GHOST PULSE — Post-Exam Statistical Cheating & Leak Detection
# ---------------------------------------------------------------------------
class PulseAnalysisRun(Base):
    __tablename__ = "pulse_analysis_runs"
    __table_args__ = (
        CheckConstraint("status IN ('completed', 'insufficient_data', 'failed')", name="ck_pulse_run_status"),
        Index("ix_pulse_run_exam_created", "exam_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="completed")
    submission_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    centre_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    question_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    timing_coverage_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    flagged_centres_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    flagged_pairs_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    irt_items_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    advisory_incident_ids_json: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list)
    triggered_by: Mapped[str] = mapped_column(String(80), nullable=False, default="custodian-admin")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    findings: Mapped[list["PulseFinding"]] = relationship(
        "PulseFinding",
        back_populates="run",
        order_by="PulseFinding.risk_score.desc()",
        cascade="all, delete-orphan",
    )


class PulseFinding(Base):
    __tablename__ = "pulse_findings"
    __table_args__ = (
        CheckConstraint(
            "finding_type IN ('centre_anomaly', 'student_person_fit', 'collusion_pair')",
            name="ck_pulse_finding_type",
        ),
        CheckConstraint("severity IN ('low', 'medium', 'high', 'critical')", name="ck_pulse_finding_severity"),
        CheckConstraint(
            "review_status IN ('advisory', 'confirmed_review', 'dismissed')",
            name="ck_pulse_finding_review_status",
        ),
        Index("ix_pulse_findings_run_type", "run_id", "finding_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    finding_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    run_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("pulse_analysis_runs.id", ondelete="CASCADE"), nullable=False
    )
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    finding_type: Mapped[str] = mapped_column(String(32), nullable=False)
    centre_id: Mapped[int] = mapped_column(Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False)
    student_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("students.id", ondelete="SET NULL"), nullable=True
    )
    partner_student_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("students.id", ondelete="SET NULL"), nullable=True
    )
    risk_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    z_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    p_value: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    fdr_q_value: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="low")
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, default="advisory")
    details_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    reviewed_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    run: Mapped[PulseAnalysisRun] = relationship("PulseAnalysisRun", back_populates="findings")


# ---------------------------------------------------------------------------
# Stage 4: Question Exposure Ledger & Capacity Tracking
# ---------------------------------------------------------------------------
class QuestionExposureEvent(Base):
    __tablename__ = "question_exposure_events"
    __table_args__ = (
        CheckConstraint(
            "new_state IN ('ACTIVE', 'REVIEW_REQUIRED', 'RESTRICTED', 'RETIRED')",
            name="ck_q_exp_new_state",
        ),
        Index("ix_q_exp_events_q_created", "question_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    question_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("questions.id", ondelete="CASCADE"), nullable=False
    )
    exam_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("exams.id", ondelete="SET NULL"), nullable=True
    )
    source_system: Mapped[str] = mapped_column(String(48), nullable=False)
    source_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    previous_state: Mapped[str] = mapped_column(String(24), nullable=False)
    new_state: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    actor_username: Mapped[str] = mapped_column(String(80), nullable=False, default="system")
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


# ---------------------------------------------------------------------------
# Stage 5: GHOST RADAR Leak Surveillance
# ---------------------------------------------------------------------------
class RadarSighting(Base):
    __tablename__ = "radar_sightings"
    __table_args__ = (
        CheckConstraint(
            "review_status IN ('queued', 'confirmed_leak', 'false_positive')",
            name="ck_radar_review_status",
        ),
        UniqueConstraint("exam_id", "content_sha256", name="uq_radar_exam_content_hash"),
        Index("ix_radar_exam_seen", "exam_id", "last_seen_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sighting_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    source_adapter: Mapped[str] = mapped_column(String(48), nullable=False)
    source_channel: Mapped[str] = mapped_column(String(120), nullable=False, default="direct_submission")
    source_url: Mapped[str | None] = mapped_column(String(400), nullable=True)
    is_mock_source: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(64), nullable=False, default="direct_text")
    matched_question_ids_json: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list)
    candidate_centres_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    attribution_status: Mapped[str] = mapped_column(String(32), nullable=False, default="insufficient_questions")
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="low")
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued")
    sighting_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    incident_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("security_incidents.id", ondelete="SET NULL"), nullable=True
    )
    exposure_updated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reviewed_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


# ---------------------------------------------------------------------------
# Stage 6: Per-Student Exam Screen Watermark
# ---------------------------------------------------------------------------
class WatermarkSessionToken(Base):
    __tablename__ = "watermark_session_tokens"
    __table_args__ = (
        UniqueConstraint("assignment_id", "paper_version", name="uq_wm_assign_paper_ver"),
        Index("ix_wm_tokens_exam_student", "exam_id", "student_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    centre_id: Mapped[int] = mapped_column(Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False)
    student_id: Mapped[int] = mapped_column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    assignment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("examination_assignments.id", ondelete="CASCADE"), nullable=False
    )
    paper_id: Mapped[int] = mapped_column(Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False)
    paper_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    seat_number: Mapped[str] = mapped_column(String(24), nullable=False, default="S-001")
    payload_hex: Mapped[str] = mapped_column(String(32), nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    hmac_tag_hex: Mapped[str] = mapped_column(String(16), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


# ---------------------------------------------------------------------------
# Stage 7: Two-Person Local Unlock Co-Sign & Silent Duress PIN
# ---------------------------------------------------------------------------
class CentreUnlockCosignSession(Base):
    __tablename__ = "centre_unlock_cosign_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_invigilator', 'approved', 'consumed', 'expired')",
            name="ck_cosign_unlock_status",
        ),
        Index("ix_cosign_unlock_centre_status", "centre_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    exam_id: Mapped[int] = mapped_column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    centre_id: Mapped[int] = mapped_column(Integer, ForeignKey("centres.id", ondelete="CASCADE"), nullable=False)
    paper_id: Mapped[int] = mapped_column(Integer, ForeignKey("papers.id", ondelete="CASCADE"), nullable=False)
    paper_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    challenge_nonce: Mapped[str] = mapped_column(String(64), nullable=False)
    centre_admin_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    invigilator_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    centre_admin_signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    invigilator_signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cosign_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    cosign_bundle_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    duress_triggered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    consumed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending_invigilator")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


# ---------------------------------------------------------------------------
# Stage 8: Anonymous Whistleblower Intake & Triage
# ---------------------------------------------------------------------------
class WhistleblowerReport(Base):
    __tablename__ = "whistleblower_reports"
    __table_args__ = (
        CheckConstraint(
            "status IN ('submitted', 'under_review', 'linked_to_case', 'dismissed')",
            name="ck_whistleblower_status",
        ),
        Index("ix_whistleblower_status_created", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)
    tracking_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    exam_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("exams.id", ondelete="SET NULL"), nullable=True
    )
    centre_code_hint: Mapped[str | None] = mapped_column(String(48), nullable=True)
    category: Mapped[str] = mapped_column(String(48), nullable=False, default="paper_leak")
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    attachment_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    attachment_excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    matched_question_ids_json: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list)
    receipt_signature_b64: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="submitted")
    linked_case_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("forensic_cases.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    reviewer_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


# ---------------------------------------------------------------------------
# Stage 10: Isolated Resilience Chaos Drills (Strictly SIMULATED)
# ---------------------------------------------------------------------------
class ChaosDrillRun(Base):
    __tablename__ = "chaos_drill_runs"
    __table_args__ = (
        CheckConstraint(
            "scenario_type IN ('compromise_to_recovery', 'offline_sms_surge', 'watermark_attribution', 'duress_lockdown_drill')",
            name="ck_chaos_drill_scenario",
        ),
        CheckConstraint("status IN ('completed', 'failed')", name="ck_chaos_drill_status"),
        Index("ix_chaos_drill_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    drill_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    scenario_type: Mapped[str] = mapped_column(String(48), nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="completed")
    exam_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("exams.id", ondelete="SET NULL"), nullable=True
    )
    config_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    results_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    detection_latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    containment_latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    recovery_latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_ttr_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    score_pct: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    created_by: Mapped[str] = mapped_column(String(80), nullable=False, default="superadmin")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
