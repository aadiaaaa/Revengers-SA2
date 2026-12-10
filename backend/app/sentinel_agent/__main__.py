"""CLI entrypoint for the GHOST SENTINEL Centre-Side Security Monitoring Agent."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from app.config import settings
from app.sentinel_agent.buffer import LocalSentinelBuffer
from app.sentinel_agent.monitor import SentinelAgentService, probe_audit_capabilities


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ghost Sentinel Centre Monitoring Agent")
    sub = parser.add_subparsers(dest="command", required=True)

    init_p = sub.add_parser("init-key", help="Generate or display device Ed25519 public key for enrollment")
    init_p.add_argument("--state-dir", required=True)

    run_p = sub.add_parser("run", help="Start monitoring protected examination storage directories")
    run_p.add_argument("--server-url", default="http://127.0.0.1:8000")
    run_p.add_argument("--centre-id", type=int, required=True)
    run_p.add_argument("--device-uid", required=True)
    run_p.add_argument("--device-code", required=True)
    run_p.add_argument("--state-dir", required=True)
    run_p.add_argument(
        "--watch",
        action="append",
        default=[],
        help="Protected directory path to monitor (repeatable)",
    )
    run_p.add_argument("--interval", type=int, default=10)
    run_p.add_argument("--once", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "init-key":
        buf = LocalSentinelBuffer(args.state_dir)
        _, pub_pem, fp = buf.ensure_device_keypair()
        print(
            json.dumps(
                {
                    "state_dir": str(Path(args.state_dir).resolve()),
                    "key_fingerprint": fp,
                    "public_key_pem": pub_pem,
                    "audit_capability": probe_audit_capabilities(),
                },
                indent=2,
            )
        )
        return 0

    if args.command == "run":
        watch_list = args.watch or [settings.package_storage_dir, settings.centre_vaults_dir]
        agent = SentinelAgentService(
            server_url=args.server_url,
            centre_id=args.centre_id,
            device_uid=args.device_uid,
            device_code=args.device_code,
            watch_paths=watch_list,
            state_dir=args.state_dir,
        )
        try:
            agent.run_loop(poll_seconds=args.interval, max_iterations=1 if args.once else None)
        finally:
            agent.close()
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
