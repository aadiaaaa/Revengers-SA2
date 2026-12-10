from __future__ import annotations

import io
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid
import zipfile

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.database import get_session_factory
from app.main import app
from app.models import (
    AuditLog,
    Centre,
    EvidenceCustodyEvent,
    Exam,
    ForensicCase,
    ForensicEvidence,
    Paper,
    Question,
    WhistleblowerReport,
)
from app.services.rbac_service import seed_dev_rbac_accounts


def test_stage8_offline_bundle_verifier_and_whistleblower(tmp_path: Path) -> None:
    SessionFactory = get_session_factory()
    exam_id: int | None = None
    case_ids: list[int] = []
    report_ids: list[int] = []

    try:
        with SessionFactory() as db:
            seed_dev_rbac_accounts(db)
            ctr = db.scalar(select(Centre).where(Centre.is_active.is_(True)).order_by(Centre.id.asc()).limit(1))
            q = db.scalar(select(Question).where(Question.status == "active").order_by(Question.id.asc()).limit(1))
            assert ctr is not None and q is not None

            suffix = uuid.uuid4().hex[:6].upper()
            exam = Exam(
                code=f"GP-WB8-{suffix}",
                title="Stage 8 Bundle & Whistleblower Exam",
                total_questions=1,
                questions_per_topic=1,
                max_per_setter=1,
                total_marks=1,
                target_easy=0,
                target_medium=1,
                target_hard=0,
                status="completed",
            )
            db.add(exam)
            db.commit()
            exam_id = exam.id
            ctr_code = ctr.code
            q_id = q.id
            q_stem = q.stem

        client = TestClient(app)

        # 1. Anonymous submission (zero auth headers!) + question matching + signed receipt + zero PII stored
        r_sub = client.post(
            "/api/whistleblower/submit",
            json={
                "category": "paper_leak",
                "summary_text": "Witnessed leaked stem circulated on private group before exam start.",
                "exam_id": exam_id,
                "centre_code_hint": ctr_code,
                "attachment_excerpt": f"Leaked text sample: {q_stem}",
            },
        )
        assert r_sub.status_code == 201, r_sub.text
        sub = r_sub.json()
        trk_code = sub["tracking_code"]
        assert sub["status"] == "submitted"
        assert sub["receipt_signature_b64"]

        with SessionFactory() as db:
            wb_row = db.scalar(select(WhistleblowerReport).where(WhistleblowerReport.report_code == sub["report_code"]))
            assert wb_row is not None
            report_ids.append(wb_row.id)
            # Plaintext tracking code is NOT persisted; only SHA-256 tracking_hash
            assert trk_code not in wb_row.tracking_hash
            assert q_id in (wb_row.matched_question_ids_json or [])

        # 2. Anonymous status check by tracking code
        r_st = client.get(f"/api/whistleblower/status/{trk_code}")
        assert r_st.status_code == 200
        assert r_st.json()["status"] == "submitted"

        # 3. Investigator authenticates & triages into a real ForensicCase
        inv_tok = client.post(
            "/api/auth/login",
            json={"identifier": "investigator1", "password": "GhostForensics!2026"},
        ).json()["access_token"]
        r_list = client.get("/api/forensics/whistleblower", headers={"Authorization": f"Bearer {inv_tok}"})
        assert r_list.status_code == 200
        assert any(r["report_code"] == sub["report_code"] for r in r_list.json())

        r_tri = client.post(
            f"/api/forensics/whistleblower/{report_ids[0]}/triage",
            headers={"Authorization": f"Bearer {inv_tok}"},
            json={"new_status": "linked_to_case", "create_case": True, "note": "Escalated to active forensic case."},
        )
        assert r_tri.status_code == 200, r_tri.text
        linked_case_id = r_tri.json()["linked_case_id"]
        assert linked_case_id is not None
        case_ids.append(linked_case_id)

        r_st2 = client.get(f"/api/whistleblower/status/{trk_code}")
        assert r_st2.status_code == 200
        assert r_st2.json()["status"] == "linked_to_case"
        assert r_st2.json()["linked_case_id"] == linked_case_id

        # 4. Export offline verifiable ZIP bundle
        r_zip = client.get(
            f"/api/forensics/cases/{linked_case_id}/offline-bundle",
            headers={"Authorization": f"Bearer {inv_tok}"},
        )
        assert r_zip.status_code == 200
        bundle_path = tmp_path / "case_bundle.zip"
        bundle_path.write_bytes(r_zip.content)

        # 5. Run standalone CLI verifier with NO DATABASE_URL & zero network
        clean_env = {"PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
        proc_ok = subprocess.run(
            [sys.executable, "-m", "app.services.offline_verifier", str(bundle_path)],
            cwd=str(Path(__file__).resolve().parents[1]),
            env=clean_env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc_ok.returncode == 0, f"Verifier failed: {proc_ok.stdout}\n{proc_ok.stderr}"
        parsed_ok = json.loads(proc_ok.stdout)
        assert parsed_ok["valid"] is True
        assert parsed_ok["checks"]["file_hashes_ok"] is True
        assert parsed_ok["checks"]["manifest_signature_ok"] is True
        assert parsed_ok["checks"]["custody_chain_ok"] is True

        # 6. Tamper 1 byte inside evidence.json -> offline_verifier MUST reject!
        tampered_path = tmp_path / "tampered_bundle.zip"
        with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zin, zipfile.ZipFile(
            tampered_path, "w", compression=zipfile.ZIP_DEFLATED
        ) as zout:
            for item in zin.infolist():
                raw = zin.read(item.filename)
                if item.filename == "evidence.json":
                    raw = raw[:-1] + (b"X" if raw[-1:] != b"X" else b"Y")
                zout.writestr(item.filename, raw)

        proc_bad = subprocess.run(
            [sys.executable, "-m", "app.services.offline_verifier", str(tampered_path)],
            cwd=str(Path(__file__).resolve().parents[1]),
            env=clean_env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc_bad.returncode == 2
        parsed_bad = json.loads(proc_bad.stdout)
        assert parsed_bad["valid"] is False
        assert parsed_bad["checks"]["file_hashes_ok"] is False
        assert any("evidence.json" in err for err in parsed_bad["errors"])
    finally:
        with SessionFactory() as db:
            if report_ids:
                db.execute(delete(WhistleblowerReport).where(WhistleblowerReport.id.in_(report_ids)))
            if case_ids:
                db.execute(delete(EvidenceCustodyEvent).where(EvidenceCustodyEvent.case_id.in_(case_ids)))
                db.execute(delete(ForensicEvidence).where(ForensicEvidence.case_id.in_(case_ids)))
                db.execute(delete(ForensicCase).where(ForensicCase.id.in_(case_ids)))
            if exam_id is not None:
                db.execute(delete(Exam).where(Exam.id == exam_id))
            db.execute(
                delete(AuditLog).where(
                    AuditLog.action.in_(["whistleblower_report_received", "forensics_offline_bundle_exported"])
                )
            )
            db.commit()
