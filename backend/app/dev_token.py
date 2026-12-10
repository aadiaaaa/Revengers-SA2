"""Safe explicit CLI helper to retrieve or initialize the local dev custodian admin token."""

from __future__ import annotations

import sys

from app.config import DEV_ADMIN_TOKEN_FILENAME, settings


def main() -> int:
    if settings.is_production:
        print(
            "Refusing to print admin token in production mode (GHOST_PAPER_ENV=production).",
            file=sys.stderr,
        )
        return 1

    settings.validate_runtime_security()
    token = settings.resolve_admin_api_token()
    if "--raw" in sys.argv:
        print(token)
    else:
        print(f"Development admin token file: {settings.signing_keys_dir}/{DEV_ADMIN_TOKEN_FILENAME}")
        print(f"Local Dev Admin Token: {token}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
