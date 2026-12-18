# Supply current evidence

Submit version `1` UTF-8 JSON through [the workflow](README.md).

## Review complete files

Inspect every listed callable, type, short artifact, assertion, passage, pointer, and consumer.
Submit one source-specific review per file/configuration, covering its requested rule IDs.
Retain confirmed violations and unresolved capabilities until repaired or supported; preserve required boundaries and actual uncertainty.
Copy current identities; select `baseline` before freezing and `candidate` afterward.
Replace placeholders with actual producer, source hashes, reasoning, and supporting `file` or `line:N` locations.

```json
{
  "version": 1,
  "kind": "semantic_evidence",
  "snapshot_id": "CURRENT_SNAPSHOT",
  "configuration_id": "REQUESTED_CONFIGURATION",
  "phase": "baseline",
  "producer": {"kind": "agent", "session_id": "ACTUAL_SESSION"},
  "rule_ids": ["REQ-34"],
  "artifact": {"path": "FILE", "source_sha256": "CURRENT_HASH", "locator": "file"},
  "status": "pass",
  "rationale": "SOURCE_SPECIFIC_REVIEW_REASON",
  "evidence": [{"path": "FILE", "sha256": "CURRENT_HASH", "locator": "line:N"}]
}
```

Submit an object or nonempty array to `record`; choose `pass`, `fail`, `unverified`, or `conflict` after inspection.
Use `@project` and its snapshot ID only for requested project artifacts.
Cite actual consumers/contracts; reject fabricated testimony and generic all-clear claims.
Copy each emitted locator exactly. Recheck ambiguous older file reviews against the individual items.
Leave sequencing, hashes, snapshots, freezing and completion to the CLI. Treat claims as agent testimony.

## Supply execution payloads

Keep the common identity/phase/producer fields; select `test_evidence` and add exactly `test_id`, `command`, `result`, `transcript`.
Supply `command` fields `argv`, absolute `cwd`, and string-valued `environment`; match the declared command and assessed tree.
Include actual timezone-aware ISO `started_at`/`ended_at` and `execution_tool`; include actual `rustc_version` or `rust_runner` for Rust.
Supply `result` fields `status`, `exit_code`, `assertion_ids`; preserve actual `stdout`/`stderr` strings in `transcript`.
Verify every required assertion location per configuration; use `test:CONFIG:TEST` only without source assertions.
Claim no independent proof of submitted judgments or transcripts.

Follow [preservation and verification gates](AGENTS.md).
