"""Stage 6: Per-Student Session-Bound Spatial ECC Exam Screen Watermark Encoder & Screenshot Decoder."""

from __future__ import annotations

import hashlib
import hmac
import struct
from typing import Any
import uuid
import zlib

import numpy as np
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    Centre,
    Exam,
    ExaminationAssignment,
    ForensicCase,
    ForensicEvidence,
    Paper,
    Student,
    WatermarkSessionToken,
)
from app.services.forensics_service import _append_custody_event
from app.services.integrity import canonical_json_bytes, sha256_hex
from app.services.rbac_service import record_audit_log

# 16-byte binary payload:
#   H exam_id (uint16)
#   H centre_id (uint16)
#   I assignment_id (uint32)
#   B paper_version (uint8)
#   3s seat_hash (first 3 bytes of SHA-256 of seat_number)
#   4s hmac_tag (first 4 bytes of HMAC-SHA256 using master_secret)
WM_STRUCT_FMT = "!HHIB3s4s"
WM_PAYLOAD_BYTES = struct.calcsize(WM_STRUCT_FMT)  # 16 bytes = 128 bits
TILE_GRID = 24  # 24x24 cells; top & left border cells (47) are sync pattern, remaining 529 hold 3x 128-bit payload = 384 bits!
CELL_PX = 4
TILE_PX = TILE_GRID * CELL_PX  # 96x96 px spatial tile


def _compute_wm_hmac(body12: bytes) -> bytes:
    secret = settings.resolve_master_secret().encode("utf-8")
    return hmac.new(secret, b"GHOST-WM-V1\x00" + body12, hashlib.sha256).digest()[:4]


def _encode_payload_bits(payload16: bytes) -> list[int]:
    bits: list[int] = []
    for byte in payload16:
        for shift in range(7, -1, -1):
            bits.append((byte >> shift) & 1)
    return bits  # 128 bits


def _decode_bits_to_bytes(bits: list[int]) -> bytes:
    out = bytearray(16)
    for idx in range(128):
        if bits[idx]:
            out[idx // 8] |= 1 << (7 - (idx % 8))
    return bytes(out)


def payload_hex_to_tile_grid(payload_hex: str) -> list[list[int]]:
    """
    Build a deterministic 24x24 binary luminance modulation matrix:
      - Row 0 and Col 0 are alternating checkerboard sync finders (1,0,1,0,...) so cropping/shifting
        can realign phase seamlessly during decoding.
      - Inner 23x23 = 529 cells store the 128-bit payload repeated 3 times (384 bits + 145 guard parity).
    """
    raw16 = bytes.fromhex(payload_hex)
    bits128 = _encode_payload_bits(raw16)
    repeated = (bits128 * 5)[: (TILE_GRID - 1) * (TILE_GRID - 1)]

    grid = [[0] * TILE_GRID for _ in range(TILE_GRID)]
    for r in range(TILE_GRID):
        for c in range(TILE_GRID):
            if r == 0 or c == 0:
                grid[r][c] = 1 if (r + c) % 2 == 0 else 0
            else:
                k = (r - 1) * (TILE_GRID - 1) + (c - 1)
                grid[r][c] = repeated[k]
    return grid


def issue_or_get_session_watermark(
    db: Session,
    *,
    assignment: ExaminationAssignment,
    paper: Paper,
) -> dict[str, Any]:
    p_ver = paper.current_version or 1
    existing = db.scalar(
        select(WatermarkSessionToken).where(
            WatermarkSessionToken.assignment_id == assignment.id,
            WatermarkSessionToken.paper_version == p_ver,
        )
    )
    if existing is None:
        seat_hash = hashlib.sha256(assignment.seat_number.encode("utf-8")).digest()[:3]
        body12 = struct.pack(
            "!HHIB3s",
            int(assignment.exam_id) & 0xFFFF,
            int(assignment.centre_id) & 0xFFFF,
            int(assignment.id) & 0xFFFFFFFF,
            int(p_ver) & 0xFF,
            seat_hash,
        )
        tag4 = _compute_wm_hmac(body12)
        payload16 = body12 + tag4
        p_hex = payload16.hex()
        existing = WatermarkSessionToken(
            token_code=f"WM-{assignment.exam_id}-{assignment.centre_id}-{assignment.id}-V{p_ver}",
            exam_id=assignment.exam_id,
            centre_id=assignment.centre_id,
            student_id=assignment.student_id,
            assignment_id=assignment.id,
            paper_id=paper.id,
            paper_version=p_ver,
            seat_number=assignment.seat_number,
            payload_hex=p_hex,
            payload_sha256=sha256_hex(payload16),
            hmac_tag_hex=tag4.hex(),
        )
        db.add(existing)
        db.commit()
        db.refresh(existing)

    return {
        "token_code": existing.token_code,
        "payload_hex": existing.payload_hex,
        "tile_grid": payload_hex_to_tile_grid(existing.payload_hex),
        "issued_at": existing.issued_at.isoformat(),
    }


def render_watermarked_test_png(
    payload_hex: str,
    *,
    width: int = 384,
    height: int = 384,
    modulation_strength: int = 18,
    background_level: int = 232,
) -> bytes:
    """
    Pure-Python + NumPy PNG renderer synthesizing a realistic light exam screen canvas
    with embedded tiled spatial watermark pattern (for real screenshot decoding & robustness testing).
    """
    grid = np.array(payload_hex_to_tile_grid(payload_hex), dtype=np.int16)
    img = np.full((height, width), background_level, dtype=np.int16)
    # Add faint synthetic exam text lines across canvas to simulate real question screen content
    for row_band in range(40, height - 30, 52):
        img[row_band : row_band + 6, 36 : width - 50] -= 42

    for y in range(height):
        gr = (y // CELL_PX) % TILE_GRID
        for x in range(width):
            gc = (x // CELL_PX) % TILE_GRID
            delta = modulation_strength if grid[gr, gc] == 1 else -modulation_strength
            img[y, x] = img[y, x] + delta

    img = np.clip(img, 0, 255).astype(np.uint8)
    return _encode_gray_png(img)


def _encode_gray_png(gray: np.ndarray) -> bytes:
    h, w = gray.shape
    raw_rows = b"".join(b"\x00" + gray[r].tobytes() for r in range(h))
    compressed = zlib.compress(raw_rows, level=6)

    def _chunk(ctype: bytes, data: bytes) -> bytes:
        return struct.pack("!I", len(data)) + ctype + data + struct.pack("!I", zlib.crc32(ctype + data) & 0xFFFFFFFF)

    ihdr = struct.pack("!IIBBBBB", w, h, 8, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", compressed) + _chunk(b"IEND", b"")


def _decode_png_to_gray(png_bytes: bytes) -> np.ndarray:
    if not png_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(status_code=422, detail="Only PNG screenshot files are supported in pure-Python decoder.")

    pos = 8
    w = h = bit_depth = color_type = 0
    idat_chunks: list[bytes] = []
    while pos + 8 <= len(png_bytes):
        length = struct.unpack("!I", png_bytes[pos : pos + 4])[0]
        ctype = png_bytes[pos + 4 : pos + 8]
        cdata = png_bytes[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            w, h, bit_depth, color_type, _, _, _ = struct.unpack("!IIBBBBB", cdata)
        elif ctype == b"IDAT":
            idat_chunks.append(cdata)
        elif ctype == b"IEND":
            break

    if bit_depth != 8 or color_type not in (0, 2, 6):
        raise HTTPException(status_code=422, detail=f"Unsupported PNG color format (depth={bit_depth}, type={color_type}).")

    bpp = {0: 1, 2: 3, 6: 4}[color_type]
    raw = zlib.decompress(b"".join(idat_chunks))
    stride = w * bpp
    recon = np.zeros((h, stride), dtype=np.uint8)
    idx = 0
    for r in range(h):
        ftype = raw[idx]
        idx += 1
        row_bytes = np.frombuffer(raw[idx : idx + stride], dtype=np.uint8).astype(np.int32)
        idx += stride
        prev_row = recon[r - 1].astype(np.int32) if r > 0 else np.zeros(stride, dtype=np.int32)
        cur = np.zeros(stride, dtype=np.int32)
        for c in range(stride):
            a = cur[c - bpp] if c >= bpp else 0
            b = prev_row[c]
            c_val = prev_row[c - bpp] if (r > 0 and c >= bpp) else 0
            x = int(row_bytes[c])
            if ftype == 0:
                val = x
            elif ftype == 1:
                val = x + a
            elif ftype == 2:
                val = x + b
            elif ftype == 3:
                val = x + ((a + b) // 2)
            elif ftype == 4:
                p = a + b - c_val
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c_val)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c_val)
                val = x + pr
            else:
                val = x
            cur[c] = val & 0xFF
        recon[r] = cur.astype(np.uint8)

    if color_type == 0:
        return recon.astype(np.float32)
    if color_type == 2:
        rgb = recon.reshape(h, w, 3).astype(np.float32)
        return 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    rgba = recon.reshape(h, w, 4).astype(np.float32)
    return 0.299 * rgba[:, :, 0] + 0.587 * rgba[:, :, 1] + 0.114 * rgba[:, :, 2]


def _extract_payload_from_gray(gray: np.ndarray) -> tuple[bytes | None, float]:
    """
    Search scale & phase shifts cleanly so cropped/resized screenshots recover the 128-bit ECC watermark.
    High-pass filter suppresses broad background/text blocks first.
    """
    h, w = gray.shape
    # Local high-pass residual against 17x17 box blur isolates 4x4 cell modulation cleanly
    kernel = 8
    padded = np.pad(gray, kernel, mode="edge")
    cs = np.cumsum(np.cumsum(padded, axis=0), axis=1)
    cs = np.pad(cs, ((1, 0), (1, 0)), mode="constant")
    local_sum = cs[2 * kernel + 1 :, 2 * kernel + 1 :] - cs[: h, 2 * kernel + 1 :] - cs[2 * kernel + 1 :, : w] + cs[: h, : w]
    local_mean = local_sum / float((2 * kernel + 1) ** 2)
    hp = gray - local_mean

    # Try nominal cell size first, plus slight scale adjustments for resized screenshots
    candidate_scales = [1.0, 0.75, 0.85, 0.9, 1.1, 1.25]
    best_payload: bytes | None = None
    best_conf = 0.0

    for sc in candidate_scales:
        cpx = CELL_PX * sc
        tile_px_f = TILE_GRID * cpx
        if h < tile_px_f or w < tile_px_f:
            continue

        # Sync search using interior [0.25*cpx, 0.75*cpx] averages along row 0 + col 0 checkerboard
        period = max(8, int(round(tile_px_f)))
        step = max(1, int(round(cpx / 2)))
        max_dy = max(1, min(period, h - int(tile_px_f) + 1))
        max_dx = max(1, min(period, w - int(tile_px_f) + 1))
        signs = np.array([1.0 if i % 2 == 0 else -1.0 for i in range(TILE_GRID)])
        sync_candidates: list[tuple[float, int, int]] = []
        # Tile count for multi-tile sync reinforcement so synthetic text/noise cannot mask true alignment
        n_tx = max(1, int(w // period))
        n_ty = max(1, int(h // period))
        for dy in range(0, max_dy, step):
            row_acc = np.zeros(w, dtype=np.float64)
            for ty_i in range(min(3, n_ty)):
                y0_r = max(0, int(round(ty_i * tile_px_f + dy + 0.25 * cpx)))
                y1_r = min(h, max(y0_r + 1, int(round(ty_i * tile_px_f + dy + 0.75 * cpx))))
                if y0_r < h and y1_r > y0_r:
                    row_acc += np.mean(hp[y0_r:y1_r, :], axis=0)
            for dx in range(0, max_dx, step):
                col_acc = np.zeros(h, dtype=np.float64)
                for tx_i in range(min(3, n_tx)):
                    x0_c = max(0, int(round(tx_i * tile_px_f + dx + 0.25 * cpx)))
                    x1_c = min(w, max(x0_c + 1, int(round(tx_i * tile_px_f + dx + 0.75 * cpx))))
                    if x0_c < w and x1_c > x0_c:
                        col_acc += np.mean(hp[:, x0_c:x1_c], axis=1)
                ys = np.clip((np.arange(TILE_GRID) * cpx + dy + cpx * 0.5).astype(int), 0, h - 1)
                xs = np.clip((np.arange(TILE_GRID) * cpx + dx + cpx * 0.5).astype(int), 0, w - 1)
                score = float(np.sum(row_acc[xs] * signs) + np.sum(col_acc[ys] * signs))
                sync_candidates.append((score, dy, dx))

        sync_candidates.sort(key=lambda item: item[0], reverse=True)
        for sync_score, cand_dy, cand_dx in sync_candidates[:12]:
            # Aggregate strictly interior [0.25*cpx, 0.75*cpx] block means across all surviving tiles
            bit_votes = np.zeros(128, dtype=np.float64)
            ty = cand_dy
            while ty + tile_px_f <= h + cpx:
                tx = cand_dx
                while tx + tile_px_f <= w + cpx:
                    for r in range(1, TILE_GRID):
                        y0 = int(round(ty + (r + 0.25) * cpx))
                        y1 = max(y0 + 1, int(round(ty + (r + 0.75) * cpx)))
                        if y0 < 0 or y1 > h:
                            continue
                        for c in range(1, TILE_GRID):
                            x0 = int(round(tx + (c + 0.25) * cpx))
                            x1 = max(x0 + 1, int(round(tx + (c + 0.75) * cpx)))
                            if x0 < 0 or x1 > w:
                                continue
                            k = (r - 1) * (TILE_GRID - 1) + (c - 1)
                            bit_idx = k % 128
                            bit_votes[bit_idx] += float(np.mean(hp[y0:y1, x0:x1]))
                    tx += tile_px_f
                ty += tile_px_f

            bits = [1 if bit_votes[b] > 0 else 0 for b in range(128)]
            cand = _decode_bits_to_bytes(bits)
            body12, tag4 = cand[:12], cand[12:]
            if hmac.compare_digest(tag4, _compute_wm_hmac(body12)):
                conf = round(float(np.mean(np.abs(bit_votes))) / max(1.0, float(np.std(hp))), 3)
                return cand, conf
            if sync_score > best_conf:
                best_conf = sync_score

    return best_payload, 0.0


def decode_screenshot_watermark(
    db: Session,
    *,
    image_bytes: bytes | None = None,
    payload_hex_override: str | None = None,
    attach_case_id: int | None = None,
    actor_username: str = "investigator",
) -> dict[str, Any]:
    raw_sha = sha256_hex(image_bytes if image_bytes is not None else (payload_hex_override or "").encode("utf-8"))
    if payload_hex_override:
        cand = bytes.fromhex(payload_hex_override.strip())
        if len(cand) != 16 or not hmac.compare_digest(cand[12:], _compute_wm_hmac(cand[:12])):
            return {"decoded": False, "reason": "Supplied watermark payload failed HMAC integrity check."}
        conf = 1.0
    else:
        assert image_bytes is not None
        gray = _decode_png_to_gray(image_bytes)
        cand, conf = _extract_payload_from_gray(gray)
        if cand is None:
            return {
                "decoded": False,
                "image_sha256": raw_sha,
                "reason": "Unable to recover valid HMAC-verified watermark tile from screenshot.",
            }

    p_hex = cand.hex()
    exam_id, centre_id, assign_id, p_ver, _ = struct.unpack("!HHIB3s", cand[:12])
    tok_row = db.scalar(
        select(WatermarkSessionToken).where(WatermarkSessionToken.payload_sha256 == sha256_hex(cand))
    )

    ctr = db.get(Centre, tok_row.centre_id if tok_row else centre_id)
    stu = db.get(Student, tok_row.student_id) if tok_row else None
    exam = db.get(Exam, tok_row.exam_id if tok_row else exam_id)

    evidence_code: str | None = None
    if attach_case_id is not None:
        fcase = db.get(ForensicCase, attach_case_id)
        if fcase is None:
            raise HTTPException(status_code=404, detail="Referenced ForensicCase not found.")
        ev_code = f"FEV-WM-{uuid.uuid4().hex[:6].upper()}"
        ev_meta = {
            "watermark_payload_hex": p_hex,
            "decoded_assignment_id": tok_row.assignment_id if tok_row else assign_id,
            "decoded_centre_id": ctr.id if ctr else centre_id,
            "decoded_student_id": stu.id if stu else None,
            "image_sha256": raw_sha,
        }
        ev = ForensicEvidence(
            evidence_uid=str(uuid.uuid4()),
            evidence_code=ev_code,
            case_id=fcase.id,
            category="screen_watermark_screenshot",
            source_system="watermark_decoder",
            source_table="watermark_session_tokens",
            source_record_id=tok_row.token_code if tok_row else p_hex,
            original_snapshot_json=ev_meta,
            original_content_hash=raw_sha,
            evidence_integrity_hash=sha256_hex(canonical_json_bytes(ev_meta)),
        )
        db.add(ev)
        db.flush()
        _append_custody_event(
            db,
            evidence=ev,
            actor_user=None,
            actor_username=actor_username,
            actor_role="INVESTIGATOR",
            action="collected",
            reason=f"Decoded session watermark from screenshot SHA-256={raw_sha[:16]}...",
        )
        evidence_code = ev_code

    record_audit_log(
        db,
        action="screen_watermark_decoded",
        resource_type="watermark_session_token",
        resource_id=tok_row.token_code if tok_row else p_hex,
        actor_username=actor_username,
        actor_role="INVESTIGATOR",
        centre_id=ctr.id if ctr else None,
        outcome="success",
        details={"assignment_id": tok_row.assignment_id if tok_row else assign_id, "image_sha256": raw_sha},
    )
    db.commit()

    return {
        "decoded": True,
        "confidence": conf,
        "image_sha256": raw_sha,
        "payload_hex": p_hex,
        "token_code": tok_row.token_code if tok_row else None,
        "exam_id": exam.id if exam else exam_id,
        "exam_code": exam.code if exam else None,
        "centre_id": ctr.id if ctr else centre_id,
        "centre_code": ctr.code if ctr else None,
        "student_id": stu.id if stu else None,
        "candidate_code": stu.candidate_code if stu else None,
        "student_name": stu.full_name if stu else None,
        "assignment_id": tok_row.assignment_id if tok_row else assign_id,
        "paper_id": tok_row.paper_id if tok_row else None,
        "paper_version": tok_row.paper_version if tok_row else p_ver,
        "seat_number": tok_row.seat_number if tok_row else None,
        "forensic_evidence_code": evidence_code,
    }
