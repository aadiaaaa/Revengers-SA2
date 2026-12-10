"""Stage 5: GHOST RADAR — Modular Leak Surveillance, Deduplication, OCR Probe & Exposure/Incident Hook."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Any
import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Exam, Paper, PaperQuestion, Question, RadarSighting, SecurityIncident
from app.services.exposure_ledger import record_question_exposure_transition
from app.services.integrity import sha256_hex
from app.services.paper_traceability import _extract_ocr_or_text_lines, match_leaked_questions
from app.services.rbac_service import record_audit_log


@dataclass(frozen=True)
class RadarArtifact:
    source_adapter: str
    source_channel: str
    source_url: str | None
    is_mock_source: bool
    raw_text: str
    raw_bytes: bytes | None = None
    filename: str | None = None


class RadarSourceAdapter(ABC):
    adapter_name: str

    @abstractmethod
    def collect(self, db: Session, *, exam: Exam, payload: dict[str, Any] | None = None) -> list[RadarArtifact]:
        """Collect external candidate leak artifacts for inspection."""


class MockPublicFeedAdapter(RadarSourceAdapter):
    """
    Explicitly-labelled MOCK public web / Telegram / Pastebin surveillance adapter.
    Pulls synthetic demo leak posts containing either real exam stem snippets (when demo_leak=True)
    or unrelated chatter so pipeline, deduplication, and uncertainty classification run without paid APIs.
    """

    adapter_name = "mock_public_feed"

    def collect(self, db: Session, *, exam: Exam, payload: dict[str, Any] | None = None) -> list[RadarArtifact]:
        opts = payload or {}
        inject_real = bool(opts.get("inject_real_question_sample", False))
        posts: list[RadarArtifact] = [
            RadarArtifact(
                source_adapter=self.adapter_name,
                source_channel="telegram:mock_exam_chatter",
                source_url="https://mock.telegram.invalid/msg/901",
                is_mock_source=True,
                raw_text="Anyone have notes from last year calculus practice sheet? Looking for study PDFs.",
            )
        ]
        if inject_real:
            sample_qs = list(
                db.scalars(
                    select(Question)
                    .join(PaperQuestion, PaperQuestion.question_id == Question.id)
                    .join(Paper, PaperQuestion.paper_id == Paper.id)
                    .where(Paper.exam_id == exam.id)
                    .order_by(Question.id.asc())
                    .limit(3)
                ).all()
            )
            if not sample_qs:
                sample_qs = list(
                    db.scalars(
                        select(Question).where(Question.status == "active").order_by(Question.id.asc()).limit(3)
                    ).all()
                )
            if sample_qs:
                combined = "\n".join(q.stem for q in sample_qs)
                posts.append(
                    RadarArtifact(
                        source_adapter=self.adapter_name,
                        source_channel="pastebin:mock_leak_channel",
                        source_url="https://mock.pastebin.invalid/raw/leakdemo",
                        is_mock_source=True,
                        raw_text=combined,
                    )
                )
        return posts


class DirectSubmissionAdapter(RadarSourceAdapter):
    adapter_name = "direct_submission"

    def collect(self, db: Session, *, exam: Exam, payload: dict[str, Any] | None = None) -> list[RadarArtifact]:
        opts = payload or {}
        txt = str(opts.get("text") or "").strip()
        raw_b = opts.get("file_bytes")
        fname = opts.get("filename")
        return [
            RadarArtifact(
                source_adapter=self.adapter_name,
                source_channel=str(opts.get("source_channel") or "direct_submission"),
                source_url=opts.get("source_url"),
                is_mock_source=False,
                raw_text=txt,
                raw_bytes=raw_b,
                filename=fname,
            )
        ]


def get_ocr_capability() -> dict[str, Any]:
    try:
        from PIL import Image  # type: ignore  # noqa: F401
        import pytesseract  # type: ignore  # noqa

        return {"ocr_available": True, "engine": "pillow_tesseract"}
    except Exception:
        return {
            "ocr_available": False,
            "engine": "text_normalization_only",
            "note": "Pillow/pytesseract not installed; screenshot image bytes fall back to embedded UTF-8 extraction or text paste.",
        }


def ingest_radar_artifact(
    db: Session,
    *,
    exam_id: int,
    artifact: RadarArtifact,
    actor_username: str = "ghost-radar",
) -> dict[str, Any]:
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail=f"Exam #{exam_id} not found.")

    extracted_lines: list[str] = []
    extraction_method = "direct_text"
    if artifact.raw_text.strip():
        extracted_lines = [ln.strip() for ln in re.split(r"[\r\n]+", artifact.raw_text) if len(ln.strip()) >= 8]
    if artifact.raw_bytes is not None:
        f_lines, f_method = _extract_ocr_or_text_lines(artifact.raw_bytes, artifact.filename)
        extracted_lines.extend(f_lines)
        extraction_method = f_method

    canonical_body = "\n".join(extracted_lines).strip() or artifact.raw_text.strip()
    if not canonical_body and artifact.raw_bytes is None:
        raise HTTPException(status_code=422, detail="Submitted RADAR artifact contains no readable content.")

    digest = sha256_hex(artifact.raw_bytes if artifact.raw_bytes is not None else canonical_body.encode("utf-8"))
    now = datetime.now(timezone.utc)

    # Deduplicate by (exam_id, content_sha256)
    existing = db.scalar(
        select(RadarSighting).where(RadarSighting.exam_id == exam.id, RadarSighting.content_sha256 == digest)
    )
    if existing is not None:
        existing.sighting_count += 1
        existing.last_seen_at = now
        db.commit()
        db.refresh(existing)
        out = _sighting_to_dict(existing)
        out["deduplicated"] = True
        return out

    # Match extracted lines against exam bank / manifests without creating a separate matching engine
    matched_qids: list[int] = []
    ranked_cands: list[dict[str, Any]] = []
    attr_status = "insufficient_questions"
    try:
        mres = match_leaked_questions(
            db,
            exam_id=exam.id,
            leaked_texts=extracted_lines or [canonical_body],
            actor_username=actor_username,
        )
        matched_qids = mres["matched_question_ids"]
        ranked_cands = mres["ranked_candidates"]
        attr_status = mres["attribution_status"]
    except HTTPException:
        # Exam may not have generated papers yet: still allow raw Question stem matching
        q_rows = list(db.scalars(select(Question).where(Question.status == "active")).all())
        low_blob = canonical_body.lower()
        for q in q_rows:
            if q.code.lower() in low_blob or (len(q.stem) >= 16 and q.stem.lower()[:28] in low_blob):
                matched_qids.append(q.id)

    n_hits = len(matched_qids)
    confidence = round(min(1.0, (n_hits / 6.0) * (1.0 if attr_status == "unique_match" else 0.7)), 3)
    severity = "critical" if n_hits >= 5 else ("high" if n_hits >= 2 else ("medium" if n_hits == 1 else "low"))

    incident_id: int | None = None
    exposure_updated = False
    if n_hits >= 1:
        top_ctr_id = ranked_cands[0]["centre_id"] if ranked_cands else None
        if top_ctr_id is not None:
            inc = SecurityIncident(
                incident_uid=str(uuid.uuid4()),
                incident_code=f"RADAR-{exam.code}-{uuid.uuid4().hex[:5].upper()}",
                centre_id=top_ctr_id,
                exam_id=exam.id,
                title=f"GHOST RADAR Matched Leak Sighting ({n_hits} question(s))",
                summary=(
                    f"Source={artifact.source_channel} matched {n_hits} question(s) "
                    f"(attribution={attr_status}, confidence={confidence:.2f}, mock={artifact.is_mock_source})."
                ),
                category="ghost_radar_leak_sighting",
                severity=severity if severity != "low" else "medium",
                escalation_level=2 if n_hits >= 2 else 1,
                escalation_label="warning_2" if n_hits >= 2 else "warning_1",
                status="open",
                event_count=1,
                flagged_centre=False,
                confirmed_compromise=False,
            )
            db.add(inc)
            db.flush()
            incident_id = inc.id

        for qid in matched_qids:
            q_obj = db.get(Question, qid)
            if q_obj is not None and q_obj.exposure_state == "ACTIVE":
                record_question_exposure_transition(
                    db,
                    question_id=qid,
                    new_state="REVIEW_REQUIRED",
                    source_system="ghost_radar",
                    reason=f"Matched in external sighting on {artifact.source_channel}",
                    actor_username=actor_username,
                    exam_id=exam.id,
                    source_ref=artifact.source_url or artifact.source_channel,
                    commit=False,
                )
                exposure_updated = True

    row = RadarSighting(
        sighting_code=f"RDR-{exam.code}-{uuid.uuid4().hex[:6].upper()}",
        exam_id=exam.id,
        source_adapter=artifact.source_adapter,
        source_channel=artifact.source_channel,
        source_url=artifact.source_url,
        is_mock_source=artifact.is_mock_source,
        content_sha256=digest,
        raw_excerpt=canonical_body[:4000] if canonical_body else "[binary artifact]",
        extraction_method=extraction_method,
        matched_question_ids_json=matched_qids,
        candidate_centres_json=ranked_cands[:10],
        attribution_status=attr_status,
        confidence_score=confidence,
        severity=severity,
        review_status="queued",
        sighting_count=1,
        incident_id=incident_id,
        exposure_updated=exposure_updated,
        first_seen_at=now,
        last_seen_at=now,
    )
    db.add(row)
    record_audit_log(
        db,
        action="ghost_radar_sighting_ingested",
        resource_type="radar_sighting",
        resource_id=row.sighting_code,
        actor_username=actor_username,
        actor_role="INVESTIGATOR",
        outcome="success",
        details={"matched_questions": n_hits, "source_adapter": artifact.source_adapter, "mock": artifact.is_mock_source},
    )
    db.commit()
    db.refresh(row)
    out = _sighting_to_dict(row)
    out["deduplicated"] = False
    return out


def scan_mock_public_channels(
    db: Session,
    *,
    exam_id: int,
    inject_real_question_sample: bool = False,
    actor_username: str = "ghost-radar",
) -> list[dict[str, Any]]:
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status_code=404, detail=f"Exam #{exam_id} not found.")
    adapter = MockPublicFeedAdapter()
    artifacts = adapter.collect(
        db,
        exam=exam,
        payload={"inject_real_question_sample": inject_real_question_sample},
    )
    return [ingest_radar_artifact(db, exam_id=exam.id, artifact=art, actor_username=actor_username) for art in artifacts]


def review_radar_sighting(
    db: Session,
    *,
    sighting_id: int,
    decision: str,
    note: str,
    reviewer_username: str,
) -> dict[str, Any]:
    row = db.get(RadarSighting, sighting_id)
    if row is None:
        raise HTTPException(status_code=404, detail="RADAR sighting not found.")
    if decision not in ("confirmed_leak", "false_positive"):
        raise HTTPException(status_code=422, detail="decision must be 'confirmed_leak' or 'false_positive'.")
    row.review_status = decision
    row.reviewed_by = reviewer_username
    row.review_note = note.strip()
    if decision == "confirmed_leak":
        for qid in row.matched_question_ids_json or []:
            q_obj = db.get(Question, qid)
            if q_obj and q_obj.exposure_state != "RETIRED":
                record_question_exposure_transition(
                    db,
                    question_id=qid,
                    new_state="RETIRED",
                    source_system="ghost_radar",
                    reason=f"Confirmed RADAR leak ({row.sighting_code}): {note.strip()}",
                    actor_username=reviewer_username,
                    exam_id=row.exam_id,
                    source_ref=row.sighting_code,
                    commit=False,
                )
    db.commit()
    db.refresh(row)
    return _sighting_to_dict(row)


def _sighting_to_dict(row: RadarSighting) -> dict[str, Any]:
    return {
        "id": row.id,
        "sighting_code": row.sighting_code,
        "exam_id": row.exam_id,
        "source_adapter": row.source_adapter,
        "source_channel": row.source_channel,
        "source_url": row.source_url,
        "is_mock_source": row.is_mock_source,
        "content_sha256": row.content_sha256,
        "raw_excerpt": row.raw_excerpt,
        "extraction_method": row.extraction_method,
        "matched_question_ids": row.matched_question_ids_json,
        "candidate_centres": row.candidate_centres_json,
        "attribution_status": row.attribution_status,
        "confidence_score": row.confidence_score,
        "severity": row.severity,
        "review_status": row.review_status,
        "sighting_count": row.sighting_count,
        "incident_id": row.incident_id,
        "exposure_updated": row.exposure_updated,
        "reviewed_by": row.reviewed_by,
        "review_note": row.review_note,
        "first_seen_at": row.first_seen_at.isoformat(),
        "last_seen_at": row.last_seen_at.isoformat(),
    }
