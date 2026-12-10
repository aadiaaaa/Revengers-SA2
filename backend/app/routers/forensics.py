"""FastAPI router for GHOST FORENSICS Phase 4 — Digital Forensics, Chain of Custody, Correlation, Attribution & Reporting."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import AuthContext, require_role
from app.database import get_db
from app.services.forensics_service import (
    add_evidence_annotation,
    assert_case_access,
    assign_case_investigator,
    close_forensic_case,
    collect_case_evidence,
    create_finding,
    create_forensic_case,
    export_evidence_package,
    finalize_forensic_report,
    generate_forensic_report,
    get_case_detail,
    get_forensics_overview,
    inspect_evidence,
    list_forensic_cases,
    render_forensic_report_pdf,
    review_finding,
    verify_evidence_integrity,
)

router = APIRouter(prefix="/api/forensics", tags=["ghost-forensics"])


def _actor_username(ctx: AuthContext) -> str:
    return ctx.user.username if ctx.user is not None else "admin_custodian"


class CreateCaseIn(BaseModel):
    title: str = Field(min_length=4, max_length=220)
    description: str = Field(min_length=5, max_length=4000)
    severity: Literal["medium", "high", "critical"] = "high"
    incident_id: int | None = None
    centre_id: int | None = None
    paper_id: int | None = None
    paper_version: int | None = None
    containment_request_id: int | None = None
    allow_multiple_for_incident: bool = False
    assigned_investigator_user_id: int | None = None


class AssignInvestigatorIn(BaseModel):
    investigator_user_id: int


class AnnotationCreateIn(BaseModel):
    content: str = Field(min_length=2, max_length=4000)
    parent_annotation_id: int | None = None


class EvidenceExportIn(BaseModel):
    reason: str = Field(default="Authorized sanitized evidence export", min_length=3, max_length=500)


class FindingCreateIn(BaseModel):
    category: str = Field(min_length=2, max_length=48)
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=5, max_length=4000)
    supporting_evidence_ids: list[int] = Field(default_factory=list)
    contradicting_evidence_ids: list[int] = Field(default_factory=list)
    confidence_level: Literal["insufficient_evidence", "low", "moderate", "high"] = "low"
    investigation_notes: str = Field(default="", max_length=4000)


class FindingReviewIn(BaseModel):
    review_status: Literal["draft", "submitted_for_review", "verified", "rejected"]
    review_note: str = Field(default="", max_length=1000)


class GenerateReportIn(BaseModel):
    executive_summary: str = Field(min_length=10, max_length=4000)
    recommendations: list[str] = Field(default_factory=list)
    limitations_override: list[str] | None = None
    amendment_reason: str | None = Field(default=None, max_length=500)


class FinalizeReportIn(BaseModel):
    approval_note: str | None = Field(default=None, max_length=500)


class CloseCaseIn(BaseModel):
    closure_reason: str = Field(min_length=5, max_length=2000)
    final_findings_summary: str = Field(min_length=5, max_length=4000)


@router.get("/overview")
def forensics_overview(
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR", permission="forensics.investigate")),
    db: Session = Depends(get_db),
):
    return get_forensics_overview(db, actor_user=ctx.user, actor_role=ctx.role_code)


@router.get("/cases")
def forensics_list_cases(
    status_filter: str | None = Query(default=None, alias="status"),
    severity: str | None = Query(default=None),
    search: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR", permission="forensics.investigate")),
    db: Session = Depends(get_db),
):
    return list_forensic_cases(
        db,
        actor_user=ctx.user,
        actor_role=ctx.role_code,
        status_filter=status_filter,
        severity_filter=severity,
        search=search,
    )


@router.post("/cases", status_code=status.HTTP_201_CREATED)
def forensics_create_case(
    payload: CreateCaseIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="forensics.admin")),
    db: Session = Depends(get_db),
):
    return create_forensic_case(
        db,
        title=payload.title,
        description=payload.description,
        severity=payload.severity,
        incident_id=payload.incident_id,
        centre_id=payload.centre_id,
        paper_id=payload.paper_id,
        paper_version=payload.paper_version,
        containment_request_id=payload.containment_request_id,
        allow_multiple_for_incident=payload.allow_multiple_for_incident,
        assigned_investigator_user_id=payload.assigned_investigator_user_id,
        actor_user=ctx.user,
        actor_username=_actor_username(ctx),
    )


@router.get("/cases/{case_id}")
def forensics_get_case(
    case_id: int,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR", permission="forensics.investigate")),
    db: Session = Depends(get_db),
):
    return get_case_detail(db, case_id=case_id, actor_user=ctx.user, actor_role=ctx.role_code)


@router.post("/cases/{case_id}/assign")
def forensics_assign_case(
    case_id: int,
    payload: AssignInvestigatorIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="forensics.admin")),
    db: Session = Depends(get_db),
):
    return assign_case_investigator(
        db,
        case_id=case_id,
        investigator_user_id=payload.investigator_user_id,
        actor_user=ctx.user,
        actor_username=_actor_username(ctx),
    )


@router.post("/cases/{case_id}/collect")
def forensics_collect_evidence(
    case_id: int,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR", permission="forensics.investigate")),
    db: Session = Depends(get_db),
):
    case = assert_case_access(db, case_id=case_id, actor_user=ctx.user, actor_role=ctx.role_code)
    res = collect_case_evidence(
        db,
        case=case,
        actor_user=ctx.user,
        actor_username=_actor_username(ctx),
        actor_role=ctx.role_code,
    )
    db.commit()
    return {
        **res,
        "case_detail": get_case_detail(db, case_id=case.id, actor_user=ctx.user, actor_role=ctx.role_code),
    }


@router.post("/cases/{case_id}/evidence/{evidence_id}/inspect")
def forensics_inspect_evidence(
    case_id: int,
    evidence_id: int,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR", permission="forensics.investigate")),
    db: Session = Depends(get_db),
):
    return inspect_evidence(
        db,
        case_id=case_id,
        evidence_id=evidence_id,
        actor_user=ctx.user,
        actor_username=_actor_username(ctx),
        actor_role=ctx.role_code,
    )


@router.post("/cases/{case_id}/evidence/{evidence_id}/verify")
def forensics_verify_evidence(
    case_id: int,
    evidence_id: int,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR", permission="forensics.investigate")),
    db: Session = Depends(get_db),
):
    return verify_evidence_integrity(
        db,
        case_id=case_id,
        evidence_id=evidence_id,
        actor_user=ctx.user,
        actor_username=_actor_username(ctx),
        actor_role=ctx.role_code,
    )


@router.post("/cases/{case_id}/evidence/{evidence_id}/annotations", status_code=status.HTTP_201_CREATED)
def forensics_annotate_evidence(
    case_id: int,
    evidence_id: int,
    payload: AnnotationCreateIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR", permission="forensics.investigate")),
    db: Session = Depends(get_db),
):
    return add_evidence_annotation(
        db,
        case_id=case_id,
        evidence_id=evidence_id,
        content=payload.content,
        parent_annotation_id=payload.parent_annotation_id,
        actor_user=ctx.user,
        actor_username=_actor_username(ctx),
        actor_role=ctx.role_code,
    )


@router.post("/cases/{case_id}/evidence/{evidence_id}/export")
def forensics_export_evidence(
    case_id: int,
    evidence_id: int,
    payload: EvidenceExportIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR", permission="forensics.investigate")),
    db: Session = Depends(get_db),
):
    return export_evidence_package(
        db,
        case_id=case_id,
        evidence_id=evidence_id,
        reason=payload.reason,
        actor_user=ctx.user,
        actor_username=_actor_username(ctx),
        actor_role=ctx.role_code,
    )


@router.post("/cases/{case_id}/findings", status_code=status.HTTP_201_CREATED)
def forensics_create_finding(
    case_id: int,
    payload: FindingCreateIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR", permission="forensics.investigate")),
    db: Session = Depends(get_db),
):
    return create_finding(
        db,
        case_id=case_id,
        category=payload.category,
        title=payload.title,
        description=payload.description,
        supporting_evidence_ids=payload.supporting_evidence_ids,
        contradicting_evidence_ids=payload.contradicting_evidence_ids,
        confidence_level=payload.confidence_level,
        investigation_notes=payload.investigation_notes,
        actor_user=ctx.user,
        actor_username=_actor_username(ctx),
        actor_role=ctx.role_code,
    )


@router.patch("/cases/{case_id}/findings/{finding_id}/review")
def forensics_review_finding(
    case_id: int,
    finding_id: int,
    payload: FindingReviewIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR", permission="forensics.investigate")),
    db: Session = Depends(get_db),
):
    return review_finding(
        db,
        case_id=case_id,
        finding_id=finding_id,
        review_status=payload.review_status,
        review_note=payload.review_note,
        actor_user=ctx.user,
        actor_username=_actor_username(ctx),
        actor_role=ctx.role_code,
    )


@router.post("/cases/{case_id}/reports", status_code=status.HTTP_201_CREATED)
def forensics_generate_report(
    case_id: int,
    payload: GenerateReportIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR", permission="forensics.investigate")),
    db: Session = Depends(get_db),
):
    return generate_forensic_report(
        db,
        case_id=case_id,
        executive_summary=payload.executive_summary,
        recommendations=payload.recommendations,
        limitations_override=payload.limitations_override,
        amendment_reason=payload.amendment_reason,
        actor_user=ctx.user,
        actor_username=_actor_username(ctx),
        actor_role=ctx.role_code,
    )


@router.post("/cases/{case_id}/reports/{report_id}/finalize")
def forensics_finalize_report(
    case_id: int,
    report_id: int,
    payload: FinalizeReportIn | None = None,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="forensics.admin")),
    db: Session = Depends(get_db),
):
    return finalize_forensic_report(
        db,
        case_id=case_id,
        report_id=report_id,
        approval_note=payload.approval_note if payload else None,
        actor_user=ctx.user,
        actor_username=_actor_username(ctx),
    )


@router.get("/cases/{case_id}/reports/{report_id}/pdf")
def forensics_download_report_pdf(
    case_id: int,
    report_id: int,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR", permission="forensics.investigate")),
    db: Session = Depends(get_db),
):
    detail = get_case_detail(db, case_id=case_id, actor_user=ctx.user, actor_role=ctx.role_code)
    rep = next((r for r in detail["reports"] if r["id"] == report_id), None)
    if rep is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Forensic report not found.")
    pdf_bytes = render_forensic_report_pdf(rep)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{rep["report_code"]}.pdf"'},
    )


@router.post("/cases/{case_id}/close")
def forensics_close_case(
    case_id: int,
    payload: CloseCaseIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", permission="forensics.admin")),
    db: Session = Depends(get_db),
):
    return close_forensic_case(
        db,
        case_id=case_id,
        closure_reason=payload.closure_reason,
        final_findings_summary=payload.final_findings_summary,
        actor_user=ctx.user,
        actor_username=_actor_username(ctx),
    )


@router.get("/cases/{case_id}/offline-bundle")
def forensics_download_offline_bundle(
    case_id: int,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR", permission="forensics.investigate")),
    db: Session = Depends(get_db),
):
    from app.services.offline_bundle import build_offline_forensic_bundle_zip

    filename, zip_bytes = build_offline_forensic_bundle_zip(
        db,
        case_id=case_id,
        actor_user=ctx.user,
        actor_role=ctx.role_code,
        actor_username=_actor_username(ctx),
    )
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class WhistleblowerTriageIn(BaseModel):
    new_status: Literal["submitted", "under_review", "linked_to_case", "dismissed"] = "under_review"
    note: str | None = Field(default=None, max_length=2000)
    link_case_id: int | None = None
    create_case: bool = False


@router.get("/whistleblower")
def forensics_list_whistleblower_reports(
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR", permission="forensics.investigate")),
    db: Session = Depends(get_db),
):
    from app.services.whistleblower_service import list_whistleblower_reports

    return list_whistleblower_reports(db)


@router.post("/whistleblower/{report_id}/triage")
def forensics_triage_whistleblower_report(
    report_id: int,
    payload: WhistleblowerTriageIn,
    ctx: AuthContext = Depends(require_role("SUPER_ADMIN", "INVESTIGATOR", permission="forensics.investigate")),
    db: Session = Depends(get_db),
):
    from app.services.whistleblower_service import triage_whistleblower_report

    return triage_whistleblower_report(
        db,
        report_id=report_id,
        new_status=payload.new_status,
        note=payload.note,
        link_case_id=payload.link_case_id,
        create_case=payload.create_case,
        actor_user=ctx.user,
        actor_username=_actor_username(ctx),
    )
