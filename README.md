# Immutable Audit Trail Changelog Vault

A local-first, append-only audit log MVP for recording who changed what and when across code, contracts, and content.

## MVP capabilities
- Append structured JSONL events with actor, UTC timestamp, source, action, and JSON details.
- Link events with a SHA-256 hash chain.
- Verify sequence numbers, event identifiers, previous hashes, and event hashes.
- Detect changed records, removed records, and reordered records.
- Verify and export a copy of the JSONL ledger.
- Python standard library only; no paid service or third-party runtime dependency.

## Requirements
Python 3.11 or newer.

## Quick start
Append an event:
```bash
python vault.py --vault ./data/audit-vault.jsonl append --actor "Abu Taher" --source "manual" --action "document.updated" --details '{"document":"policy.md","version":2}'
```
Verify:
```bash
python vault.py --vault ./data/audit-vault.jsonl verify
```
Export a verified copy:
```bash
python vault.py --vault ./data/audit-vault.jsonl export --output ./exports/audit-vault.jsonl
```
Run tests:
```bash
python -m unittest discover -s tests -v
```

## Event format
Each JSONL event contains `schema_version`, `sequence`, `event_id`, UTC `occurred_at`, `actor`, `source`, `action`, `details`, `previous_hash`, and `event_hash`. The hash is SHA-256 over canonical JSON excluding the event's own hash. The first event links to a zero-hash genesis value.

## Security and immutability boundary
**This MVP is tamper-evident, not independently immutable storage.** The chain detects edits, deletions, and reordering when checked against a trusted prior head hash. A privileged administrator who can replace the entire file can recompute every hash. `O_APPEND` and restrictive file permissions are safeguards, not a WORM guarantee. This initial MVP is single-writer; concurrent writers are not coordinated.

A later separately reviewed release should consider externally held signed checkpoints, independent timestamping, and/or write-once object storage with retention lock. Those integrations are not implemented. Do not treat this MVP as a legal evidence system or compliance certification.

## Data handling
- The vault is stored locally at the path supplied with `--vault`.
- Export copies the verified JSONL file; it does not encrypt it.
- Do not put passwords, API keys, access tokens, or other secrets in event details.
- Back up the ledger and its trusted head hash independently.

## Project boundary
This repository contains only the Immutable Audit Trail Changelog Vault. It does not include or depend on Evidence-Linked Decision Memory or AI Hallucination Fact Check Gatekeeper.
