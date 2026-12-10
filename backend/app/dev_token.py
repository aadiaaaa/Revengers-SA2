"""Safe explicit CLI helper to generate/retrieve local dev custodian or trustee tokens."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from app.config import DEV_ADMIN_TOKEN_FILENAME, settings
from app.services.trustee_credentials import (
    DEFAULT_TRUSTEE_DESIGNATIONS,
    get_credentials_file_path,
    parse_trustee_credentials_file,
)
from app.services.trustee_service import (
    DEFAULT_TRUSTEES,
    load_or_create_dev_trustee_token,
    regenerate_dev_trustee_token,
)


def _prompt_regenerate_confirmation(targets: list[str], existing: dict) -> bool:
    print("[WARNING] Existing trustee credential(s) found — regenerating will invalidate old tokens:")
    for code in targets:
        rec = existing.get(code)
        if rec is not None:
            print(
                f"  - {code} ({rec.designation}) | Status: {rec.status} | Generated At: {rec.generated_at}"
            )
        else:
            print(f"  - {code} (existing .token file present)")

    if not sys.stdin or not sys.stdin.isatty():
        print(
            "[ABORTED] Refusing to overwrite existing credentials without interactive confirmation or --yes.",
            file=sys.stderr,
        )
        return False

    reply = input("Type 'yes' to confirm replacing existing credential(s): ").strip().lower()
    if reply != "yes":
        print("[ABORTED] Existing credentials preserved without modification.")
        return False
    return True


def _process_trustee_codes(
    codes: list[str],
    *,
    regenerate: bool,
    yes: bool,
    raw: bool,
) -> int:
    existing_records = parse_trustee_credentials_file()
    token_dir = Path(settings.trustee_keys_dir).resolve()

    if regenerate:
        already_present = [
            c
            for c in codes
            if c in existing_records or (token_dir / f"{c}.token").exists()
        ]
        if already_present and not yes:
            if not _prompt_regenerate_confirmation(already_present, existing_records):
                return 1

    creds_path = get_credentials_file_path()
    for code in codes:
        had_prior = code in existing_records or (token_dir / f"{code}.token").exists()
        designation = DEFAULT_TRUSTEE_DESIGNATIONS.get(
            code, f"{code} — Examination Release Trustee"
        )
        if regenerate:
            tok, creds_path = regenerate_dev_trustee_token(
                code,
                designation=designation,
                confirm_overwrite=True,
            )
            action_label = "Regenerated credential (replaced prior token)" if had_prior else "Generated new credential"
        else:
            tok = load_or_create_dev_trustee_token(
                code,
                designation=designation,
            )
            action_label = (
                "Preserved existing credential (no overwrite)"
                if had_prior
                else "Generated new credential"
            )

        updated_records = parse_trustee_credentials_file()
        rec = updated_records.get(code)
        saved_ok = rec is not None and rec.access_token == tok and creds_path.exists()
        status_str = rec.status if rec is not None else "Active"

        if raw:
            print(tok if len(codes) == 1 else f"{code}={tok}")
        else:
            print(f"Trustee Generated/Loaded: {code} ({designation})")
            print(f"Action: {action_label}")
            print(f"Credential Status: {status_str}")
            print(f"Saved to Credentials Store: {'YES' if saved_ok else 'NO'}")
            print(f"Credentials File Location: {creds_path}")
            print(f"Trustee dev token file: {(token_dir / f'{code}.token')}")
            print(f"Trustee Auth Token ({code}): {tok}")
            if len(codes) > 1:
                print("-" * 60)

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Retrieve or generate local dev auth tokens (never for production plaintext storage)."
    )
    parser.add_argument("--trustee", help="Trustee code (e.g. TR-01) to retrieve/generate dev trustee token.")
    parser.add_argument(
        "--all-trustees",
        action="store_true",
        help="Generate/verify credentials for all five trustees (TR-01 through TR-05).",
    )
    parser.add_argument(
        "--regenerate",
        action="store_true",
        help="Replace existing trustee token(s) after explicit confirmation.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Confirm credential regeneration non-interactively when used with --regenerate.",
    )
    parser.add_argument("--raw", action="store_true", help="Print only the raw token value.")
    args = parser.parse_args()

    if settings.is_production:
        print(
            "Refusing plaintext credential generation/storage in production mode (GHOST_PAPER_ENV=production). "
            "Production tokens must be stored as server-side SHA-256 hashes only and issued via one-time delivery.",
            file=sys.stderr,
        )
        return 1

    settings.validate_runtime_security()

    if args.all_trustees:
        all_codes = [t[0] for t in DEFAULT_TRUSTEES]
        return _process_trustee_codes(
            all_codes,
            regenerate=args.regenerate,
            yes=args.yes,
            raw=args.raw,
        )

    if args.trustee:
        code = args.trustee.strip().upper()
        return _process_trustee_codes(
            [code],
            regenerate=args.regenerate,
            yes=args.yes,
            raw=args.raw,
        )

    token = settings.resolve_admin_api_token()
    if args.raw:
        print(token)
    else:
        print(f"Development admin token file: {settings.signing_keys_dir}/{DEV_ADMIN_TOKEN_FILENAME}")
        print(f"Local Dev Admin Token: {token}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
