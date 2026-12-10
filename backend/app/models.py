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
    x25519_public_key_b64: Mapped[str | None] = mapped_column(String(64), nullable=True)
    key_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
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
            "code IN ('SUPER_ADMIN', 'EXAM_TRUSTEE', 'SETTER', 'CENTRE_ADMIN', 'INVIGILATOR', 'STUDENT')",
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
            "role_code IN ('SUPER_ADMIN', 'EXAM_TRUSTEE', 'SETTER', 'CENTRE_ADMIN', 'INVIGILATOR', 'STUDENT')",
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
            "status IN ('scheduled', 'live', 'completed', 'locked')",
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
    seat_number: Mapped[str] = mapped_column(String(24), nullable=False, default="S-001")
    attendance_status: Mapped[str] = mapped_column(String(24), nullable=False, default="present")
    submission_status: Mapped[str] = mapped_column(String(24), nullable=False, default="not_started")
    responses_json: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False, default=dict)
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
