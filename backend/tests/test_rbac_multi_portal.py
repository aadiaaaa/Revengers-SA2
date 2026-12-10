from __future__ import annotations

import json

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from app.config import settings
from app.database import get_session_factory
from app.models import (
    Centre,
    EncryptedPackage,
    ExamSession,
    ExaminationAssignment,
    Invigilator,
    Setter,
    Student,
    User,
)
from app.services.rbac_service import compute_totp, seed_dev_rbac_accounts


def _login(client: TestClient, identifier: str, password: str, totp_code: str | None = None) -> dict:
    payload = {"identifier": identifier, "password": password}
    if totp_code is not None:
        payload["totp_code"] = totp_code
    resp = client.post("/api/auth/login", json=payload)
    assert resp.status_code == 200, f"Login failed for {identifier}: {resp.status_code} {resp.text}"
    return resp.json()


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _ensure_pipeline_ready(admin_client) -> tuple[int, int, int]:
    regs = admin_client.get("/api/registry").json()
    if regs:
        reg = regs[0]
        return reg["exam_id"], reg["job_id"], reg["id"]

    jobs = admin_client.get("/api/factory/jobs").json()
    completed = [j for j in jobs if j["status"] == "completed" and j["generated_papers"] == 500]
    if completed:
        exam_id = completed[0]["exam_id"]
        job_id = completed[0]["id"]
    else:
        seed = admin_client.post("/api/factory/seed-benchmark?reset=true")
        assert seed.status_code == 200, seed.text
        exams = admin_client.get("/api/exams").json()
        exam_id = exams[0]["id"]
        gen = admin_client.post(
            "/api/factory/generate",
            json={
                "exam_id": exam_id,
                "seed": 202601,
                "paper_count": 500,
                "run_async": False,
                "auto_integrate": False,
            },
        )
        assert gen.status_code == 201, gen.text
        job_id = gen.json()["id"]

    bulk_enc = admin_client.post(
        "/api/crypto/packages/generate-bulk",
        json={"job_id": job_id, "force_new_version": False},
    )
    assert bulk_enc.status_code == 200, bulk_enc.text

    reg_resp = admin_client.post(
        "/api/registry",
        json={"exam_id": exam_id, "job_id": job_id, "initiated_by": "rbac-test"},
    )
    assert reg_resp.status_code == 201, reg_resp.text
    return exam_id, job_id, reg_resp.json()["id"]


def test_rbac_all_six_portals_isolation_quorum_and_security(
    client: TestClient, admin_client
) -> None:
    exam_id, job_id, registry_id = _ensure_pipeline_ready(admin_client)

    with get_session_factory()() as db:
        seed_dev_rbac_accounts(db)

    # 0. Default-deny: unauthenticated direct API calls MUST return 401
    for url in [
        "/api/questions",
        "/api/papers",
        "/api/dashboard/overview",
        "/api/admin/users",
        "/api/setter/overview",
        "/api/centre/overview",
        "/api/invigilator/overview",
        "/api/student/overview",
        "/api/trustee/overview",
    ]:
        r = client.get(url)
        assert r.status_code == 401, f"Expected 401 on {url}, got {r.status_code}: {r.text}"

    # No public registration endpoint
    assert client.post("/api/auth/register", json={"username": "evil"}).status_code in (404, 405)

    # 1. Every role logs in via /api/auth/login and resolves to exact server portal
    expected_logins = [
        ("superadmin", "GhostAdmin!2026", "SUPER_ADMIN", "/admin"),
        ("trustee1", "GhostTrustee!2026", "EXAM_TRUSTEE", "/trustee"),
        ("trustee2", "GhostTrustee!2026", "EXAM_TRUSTEE", "/trustee"),
        ("trustee3", "GhostTrustee!2026", "EXAM_TRUSTEE", "/trustee"),
        ("setter1", "GhostSetter!2026", "SETTER", "/setter"),
        ("setter2", "GhostSetter!2026", "SETTER", "/setter"),
        ("centre1", "GhostCentre!2026", "CENTRE_ADMIN", "/centre"),
        ("centre2", "GhostCentre!2026", "CENTRE_ADMIN", "/centre"),
        ("invig1", "GhostInvig!2026", "INVIGILATOR", "/invigilator"),
        ("invig2", "GhostInvig!2026", "INVIGILATOR", "/invigilator"),
        ("student1", "GhostStudent!2026", "STUDENT", "/student"),
        ("student3", "GhostStudent!2026", "STUDENT", "/student"),
    ]
    sessions: dict[str, dict] = {}
    for uname, pw, exp_role, exp_prefix in expected_logins:
        login_res = _login(client, uname, pw)
        assert login_res["role_code"] == exp_role
        assert login_res["portal_prefix"] == exp_prefix
        assert login_res["user"]["username"] == uname
        sessions[uname] = login_res

    admin_tok = sessions["superadmin"]["access_token"]
    s1_tok = sessions["setter1"]["access_token"]
    s2_tok = sessions["setter2"]["access_token"]
    c1_tok = sessions["centre1"]["access_token"]
    c2_tok = sessions["centre2"]["access_token"]
    inv1_tok = sessions["invig1"]["access_token"]
    stu1_tok = sessions["student1"]["access_token"]
    stu3_tok = sessions["student3"]["access_token"]

    # 2. Students cannot access setter, trustee, centre, invigilator, or admin routes
    for forbidden_url in [
        "/api/questions",
        "/api/papers",
        "/api/admin/users",
        "/api/setter/questions",
        "/api/trustee/overview",
        "/api/centre/overview",
        "/api/invigilator/students",
        "/api/factory/jobs",
    ]:
        assert client.get(forbidden_url, headers=_hdr(stu1_tok)).status_code == 403

    # Student 1 cannot view Student 3's exam assignment; Student exam never returns correct_option
    with get_session_factory()() as db:
        stu1_u = db.scalar(select(User).where(User.username == "student1"))
        stu3_u = db.scalar(select(User).where(User.username == "student3"))
        assert stu1_u and stu3_u
        stu1_row = db.scalar(select(Student).where(Student.user_id == stu1_u.id))
        stu3_row = db.scalar(select(Student).where(Student.user_id == stu3_u.id))
        assert stu1_row and stu3_row
        assign3 = db.scalar(
            select(ExaminationAssignment).where(ExaminationAssignment.student_id == stu3_row.id)
        )
        assert assign3 is not None
        assign3_id = assign3.id

    assert (
        client.get(f"/api/student/exam?assignment_id={assign3_id}", headers=_hdr(stu1_tok)).status_code
        == 403
    )

    # Student exam MUST be blocked (403) before 3-of-5 trustee authorization
    assert client.get("/api/student/exam", headers=_hdr(stu1_tok)).status_code == 403

    # 3. Setters submit directly & cannot read/edit other setters' private questions
    setter_topics = client.get("/api/setter/topics", headers=_hdr(s1_tok)).json()
    assert len(setter_topics) >= 1
    q_create = client.post(
        "/api/setter/questions",
        json={
            "topic_id": setter_topics[0]["id"],
            "stem": "Which invariant preserves strict RBAC isolation across setters in Ghost Paper?",
            "option_a": "Setter ownership enforced server-side",
            "option_b": "Unauthenticated client filter",
            "option_c": "Frontend route hiding",
            "option_d": "Shared writable global table",
            "correct_option": "A",
            "difficulty": "medium",
            "status": "active",
        },
        headers=_hdr(s1_tok),
    )
    assert q_create.status_code == 201, q_create.text
    s1_qid = q_create.json()["id"]

    # Setter 2 does not see Setter 1's question and gets 403 accessing or editing it
    s2_list = client.get("/api/setter/questions?page_size=200", headers=_hdr(s2_tok)).json()
    assert all(item["id"] != s1_qid for item in s2_list["items"])
    assert client.get(f"/api/setter/questions/{s1_qid}", headers=_hdr(s2_tok)).status_code == 403
    assert (
        client.patch(
            f"/api/setter/questions/{s1_qid}",
            json={"difficulty": "hard"},
            headers=_hdr(s2_tok),
        ).status_code
        == 403
    )

    # 4. Centre A cannot access Centre B's data
    c1_id = sessions["centre1"]["user"]["centre_id"]
    c2_id = sessions["centre2"]["user"]["centre_id"]
    assert c1_id != c2_id

    assert (
        client.get(f"/api/centre/overview?centre_id={c2_id}", headers=_hdr(c1_tok)).status_code
        == 403
    )
    c1_pkgs = client.get("/api/centre/packages", headers=_hdr(c1_tok)).json()
    assert len(c1_pkgs) >= 1
    assert (
        client.post(f"/api/centre/packages/{c1_pkgs[0]['id']}/verify", headers=_hdr(c2_tok)).status_code
        == 403
    )
    # Verify own package succeeds
    assert (
        client.post(f"/api/centre/packages/{c1_pkgs[0]['id']}/verify", headers=_hdr(c1_tok)).status_code
        == 200
    )

    with get_session_factory()() as db:
        c2_inv = db.scalar(select(Invigilator).where(Invigilator.centre_id == c2_id))
        c2_sess = db.scalar(select(ExamSession).where(ExamSession.centre_id == c2_id))
        assert c2_inv and c2_sess
        c2_inv_id, c2_sess_id = c2_inv.id, c2_sess.id

    assert (
        client.post(f"/api/centre/invigilators/{c2_inv_id}/suspend", headers=_hdr(c1_tok)).status_code
        == 403
    )

    # 5. Invigilator cannot access administrative routes or cross-centre sessions
    assert client.get("/api/admin/users", headers=_hdr(inv1_tok)).status_code == 403
    assert client.get("/api/questions", headers=_hdr(inv1_tok)).status_code == 403
    assert client.get("/api/centre/invigilators", headers=_hdr(inv1_tok)).status_code == 403
    assert (
        client.get(f"/api/invigilator/students?session_id={c2_sess_id}", headers=_hdr(inv1_tok)).status_code
        == 403
    )

    inv_students = client.get("/api/invigilator/students", headers=_hdr(inv1_tok)).json()
    assert len(inv_students) >= 1
    att_resp = client.patch(
        f"/api/invigilator/assignments/{inv_students[0]['assignment_id']}/attendance",
        json={"attendance_status": "flagged"},
        headers=_hdr(inv1_tok),
    )
    assert att_resp.status_code == 200
    inc_resp = client.post(
        "/api/invigilator/incidents",
        json={
            "student_id": inv_students[0]["student_id"],
            "severity": "high",
            "category": "unauthorized_device",
            "title": "Smartwatch noticed during inspection",
            "description": "Device confiscated and logged by room invigilator.",
        },
        headers=_hdr(inv1_tok),
    )
    assert inc_resp.status_code == 201

    # 6, 7, 8, 9. Trustees logged in via /login (EXAM_TRUSTEE) approve release request (3-of-5 quorum)
    req_resp = client.post(
        "/api/release/requests",
        json={
            "exam_id": exam_id,
            "registry_id": registry_id,
            "release_scope": "all_centres",
            "window_minutes": 180,
            "initiated_by": "superadmin",
        },
        headers=_hdr(admin_tok),
    )
    assert req_resp.status_code == 201, req_resp.text
    req_id = req_resp.json()["id"]

    tr1_tok = sessions["trustee1"]["access_token"]
    tr2_tok = sessions["trustee2"]["access_token"]
    tr3_tok = sessions["trustee3"]["access_token"]

    # Super Admin session cannot approve as trustee via Trustee Portal
    assert (
        client.post(
            f"/api/trustee/requests/{req_id}/approve",
            json={"confirm_verification": True},
            headers=_hdr(admin_tok),
        ).status_code
        == 403
    )

    # Verify integrity as trustee1, then approve cleanly with trustee1 & trustee2
    assert (
        client.post(f"/api/trustee/requests/{req_id}/verify-integrity", headers=_hdr(tr1_tok)).status_code
        == 200
    )
    a1 = client.post(
        f"/api/trustee/requests/{req_id}/approve",
        json={"confirm_verification": True},
        headers=_hdr(tr1_tok),
    )
    assert a1.status_code == 200
    assert a1.json()["approval_count"] == 1

    # Duplicate approval rejected (409)
    assert (
        client.post(
            f"/api/trustee/requests/{req_id}/approve",
            json={"confirm_verification": True},
            headers=_hdr(tr1_tok),
        ).status_code
        == 409
    )

    a2 = client.post(
        f"/api/trustee/requests/{req_id}/approve",
        json={"confirm_verification": True},
        headers=_hdr(tr2_tok),
    )
    assert a2.status_code == 200
    assert a2.json()["approval_count"] == 2

    # 2 approvals DO NOT authorize release
    assert (
        client.post(f"/api/release/requests/{req_id}/authorize", headers=_hdr(admin_tok)).status_code
        == 422
    )

    # 3rd approval makes release eligible and authorizes cleanly
    a3 = client.post(
        f"/api/trustee/requests/{req_id}/approve",
        json={"confirm_verification": True},
        headers=_hdr(tr3_tok),
    )
    assert a3.status_code == 200
    assert a3.json()["approval_count"] == 3
    assert a3.json()["display_status"] == "quorum_reached"
    assert (
        client.post(f"/api/release/requests/{req_id}/authorize", headers=_hdr(admin_tok)).status_code
        == 200
    )

    # After 3-of-5 authorization, Student 1 is READY but still cannot fetch questions until clicking Start Examination
    assert client.get("/api/student/exam", headers=_hdr(stu1_tok)).status_code == 403
    start_r = client.post("/api/student/exam/start", headers=_hdr(stu1_tok))
    assert start_r.status_code == 200, start_r.text
    assert start_r.json()["exam_state"] == "IN_PROGRESS"

    stu_exam = client.get("/api/student/exam", headers=_hdr(stu1_tok))
    assert stu_exam.status_code == 200, stu_exam.text
    exam_json = stu_exam.json()
    assert len(exam_json["questions"]) == 90
    assert "correct_option" not in json.dumps(exam_json)

    save_r = client.post(
        "/api/student/exam/save",
        json={"responses": {"1": "A", "2": "C"}},
        headers=_hdr(stu1_tok),
    )
    assert save_r.status_code == 200
    assert save_r.json()["answered_count"] == 2

    sub_r = client.post(
        "/api/student/exam/submit",
        json={"responses": {"3": "B"}},
        headers=_hdr(stu1_tok),
    )
    assert sub_r.status_code == 200
    assert sub_r.json()["submission_status"] == "submitted"
    assert sub_r.json()["answered_count"] == 3
    assert (
        client.post(
            "/api/student/exam/save",
            json={"responses": {"4": "D"}},
            headers=_hdr(stu1_tok),
        ).status_code
        == 409
    )

    # 10. Suspended accounts cannot continue using an active session OR log in again
    s2_id = sessions["setter2"]["user"]["id"]
    try:
        susp = client.post(f"/api/admin/users/{s2_id}/suspend", headers=_hdr(admin_tok))
        assert susp.status_code == 200
        assert client.get("/api/setter/overview", headers=_hdr(s2_tok)).status_code == 401
        assert (
            client.post(
                "/api/auth/login",
                json={"identifier": "setter2", "password": "GhostSetter!2026"},
            ).status_code
            == 403
        )
    finally:
        assert (
            client.post(f"/api/admin/users/{s2_id}/activate", headers=_hdr(admin_tok)).status_code
            == 200
        )

    # 11. Password reset + TOTP MFA workflow + Logout session invalidation
    rst_req = client.post("/api/auth/reset-password/request", json={"identifier": "student2"})
    assert rst_req.status_code == 200
    rst_tok = rst_req.json()["dev_reset_token"]
    assert rst_tok
    rst_conf = client.post(
        "/api/auth/reset-password/confirm",
        json={"reset_token": rst_tok, "new_password": "NewStudentPass!2026"},
    )
    assert rst_conf.status_code == 200
    assert (
        client.post(
            "/api/auth/login",
            json={"identifier": "student2", "password": "GhostStudent!2026"},
        ).status_code
        == 401
    )
    stu2_login = _login(client, "student2", "NewStudentPass!2026")
    # Reset back to original demo password for repeatability
    assert (
        client.post(
            "/api/auth/change-password",
            json={"current_password": "NewStudentPass!2026", "new_password": "GhostStudent!2026"},
            headers=_hdr(stu2_login["access_token"]),
        ).status_code
        == 200
    )

    # TOTP MFA test on setter1
    mfa_setup = client.post("/api/auth/mfa/setup", headers=_hdr(s1_tok)).json()
    code_now = compute_totp(mfa_setup["secret_b32"])
    assert (
        client.post("/api/auth/mfa/enable", json={"totp_code": code_now}, headers=_hdr(s1_tok)).status_code
        == 200
    )
    mfa_gate = client.post(
        "/api/auth/login",
        json={"identifier": "setter1", "password": "GhostSetter!2026"},
    )
    assert mfa_gate.status_code == 401
    assert "MFA_REQUIRED" in mfa_gate.json()["detail"]
    mfa_ok = _login(client, "setter1", "GhostSetter!2026", totp_code=compute_totp(mfa_setup["secret_b32"]))
    assert client.post("/api/auth/mfa/disable", headers=_hdr(mfa_ok["access_token"])).status_code == 200
    assert client.post("/api/auth/logout", headers=_hdr(mfa_ok["access_token"])).status_code == 200
    assert client.get("/api/setter/overview", headers=_hdr(mfa_ok["access_token"])).status_code == 401

    # Verify global audit logs recorded authentication and permission denials
    logs = client.get("/api/admin/audit?limit=100", headers=_hdr(admin_tok)).json()
    actions = {row["action"] for row in logs}
    assert "user_login_succeeded" in actions
    assert "boundary_denied" in actions or "access_denied_role" in actions
    assert "admin_user_suspended" in actions
    assert "student_exam_submitted" in actions
    assert "invigilator_incident_reported" in actions


def test_production_mode_disables_demo_account_seeding(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "environment", "production")
    with get_session_factory()() as db:
        assert seed_dev_rbac_accounts(db) is None
