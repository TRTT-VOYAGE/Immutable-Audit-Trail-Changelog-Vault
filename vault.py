#!/usr/bin/env python3
"""Local-first append-only audit log with a SHA-256 hash chain.

The hash chain detects accidental or partial tampering. It is not a
trusted timestamp service or WORM storage: an administrator able to
rewrite the entire file can recompute the chain.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

GENESIS_HASH = "0" * 64
SCHEMA_VERSION = 1


class VaultError(Exception):
    """Raised for invalid vault operations."""


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def event_digest(event: dict[str, Any]) -> str:
    body = {key: value for key, value in event.items() if key != "event_hash"}
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


def read_events(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    events: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, start=1):
                if not line.strip():
                    raise VaultError(f"Blank line at line {line_number}")
                try:
                    value = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise VaultError(f"Invalid JSON at line {line_number}: {exc.msg}") from exc
                if not isinstance(value, dict):
                    raise VaultError(f"Event at line {line_number} must be a JSON object")
                events.append(value)
    except OSError as exc:
        raise VaultError(f"Cannot read vault: {exc}") from exc
    return events


def verify_events(events: list[dict[str, Any]]) -> dict[str, Any]:
    previous = GENESIS_HASH
    seen_ids: set[str] = set()
    for expected_sequence, event in enumerate(events, start=1):
        required = {
            "schema_version", "sequence", "event_id", "occurred_at",
            "actor", "source", "action", "details", "previous_hash", "event_hash",
        }
        missing = sorted(required - event.keys())
        if missing:
            raise VaultError(f"Event {expected_sequence} missing fields: {', '.join(missing)}")
        if event["schema_version"] != SCHEMA_VERSION:
            raise VaultError(f"Unsupported schema version at event {expected_sequence}")
        if event["sequence"] != expected_sequence:
            raise VaultError(f"Sequence mismatch at event {expected_sequence}")
        if not isinstance(event["details"], dict):
            raise VaultError(f"Details must be an object at event {expected_sequence}")
        if event["event_id"] in seen_ids:
            raise VaultError(f"Duplicate event_id at event {expected_sequence}")
        if event["previous_hash"] != previous:
            raise VaultError(f"Previous-hash mismatch at event {expected_sequence}")
        expected_hash = event_digest(event)
        if event["event_hash"] != expected_hash:
            raise VaultError(f"Event hash mismatch at event {expected_sequence}")
        seen_ids.add(event["event_id"])
        previous = expected_hash
    return {
        "valid": True,
        "event_count": len(events),
        "head_hash": previous,
        "message": "Vault integrity verified",
    }


def verify_vault(path: Path) -> dict[str, Any]:
    return verify_events(read_events(path))


def append_event(
    path: Path, *, actor: str, source: str, action: str, details: dict[str, Any]
) -> dict[str, Any]:
    for label, value in (("actor", actor), ("source", source), ("action", action)):
        if not value.strip():
            raise VaultError(f"{label} must not be empty")
    if not isinstance(details, dict):
        raise VaultError("details must be a JSON object")

    path.parent.mkdir(parents=True, exist_ok=True)
    events = read_events(path)
    state = verify_events(events)
    event = {
        "schema_version": SCHEMA_VERSION,
        "sequence": len(events) + 1,
        "event_id": str(uuid.uuid4()),
        "occurred_at": datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z"),
        "actor": actor,
        "source": source,
        "action": action,
        "details": details,
        "previous_hash": state["head_hash"],
    }
    event["event_hash"] = event_digest(event)
    encoded = canonical_json(event) + "\n"

    # O_APPEND prevents this process from seeking backwards before writing.
    # It does not prevent a privileged user from rewriting the file.
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        with os.fdopen(descriptor, "a", encoding="utf-8") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError as exc:
        raise VaultError(f"Cannot append event: {exc}") from exc
    return event


def export_vault(source: Path, destination: Path) -> dict[str, Any]:
    state = verify_vault(source)
    if source.resolve() == destination.resolve():
        raise VaultError("Export destination must differ from source")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    return {"exported": True, "destination": str(destination), **state}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trtt-vault",
        description="Append-only JSONL audit log with SHA-256 chain verification.",
    )
    parser.add_argument("--vault", type=Path, default=Path("audit-vault.jsonl"))
    commands = parser.add_subparsers(dest="command", required=True)

    append = commands.add_parser("append", help="Append one audit event")
    append.add_argument("--actor", required=True)
    append.add_argument("--source", required=True)
    append.add_argument("--action", required=True)
    append.add_argument("--details", default="{}", help="JSON object")

    commands.add_parser("verify", help="Verify the complete hash chain")

    export = commands.add_parser("export", help="Verify and copy the JSONL vault")
    export.add_argument("--output", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "append":
            try:
                details = json.loads(args.details)
            except json.JSONDecodeError as exc:
                raise VaultError(f"--details is not valid JSON: {exc.msg}") from exc
            event = append_event(
                args.vault, actor=args.actor, source=args.source,
                action=args.action, details=details,
            )
            print(json.dumps({"appended": True, "event": event}, ensure_ascii=False, indent=2))
        elif args.command == "verify":
            print(json.dumps(verify_vault(args.vault), indent=2))
        elif args.command == "export":
            print(json.dumps(export_vault(args.vault, args.output), indent=2))
        return 0
    except (VaultError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
