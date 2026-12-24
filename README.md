# Build Quality and Cleanup

Audit build quality in Python and Rust projects to find cleanup work and record evidence before final verification.

**Who it helps**

Developers reviewing a build after its tests pass.

## Why it matters

Passing tests can leave cleanup issues outside the test suite.

A saved audit ties each finding to the files included in the review.

## Quick start

Use this folder on its own with any supported project. Install Python 3.14 and follow the [setup instructions](#set-up-and-run-the-audit) below.

Start with passing tests and a defined project scope.

1. Read [the requirements](REQUIREMENTS.md) and [agent duties](AGENTS.md).
2. Adapt [the scope file](scope.example.json) and run the audit command below.

**Expected result**

You get a saved review for the selected project scope.

## Limits

Check the evidence against the [protocol](PROTOCOL.md). Run final verification after cleanup. The audit covers only the declared scope.

## Set up and run the audit

Open PowerShell in the extracted folder. Create a virtual environment here, outside the project you are auditing. Replace the example project, scope and results paths with your own.

```powershell
python -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install --only-binary=:all: -r requirements.txt
& $python -B audit.py --help
& $python -B audit.py audit --compact --project 'C:\project' --mode python --scope 'C:\scope.json' --runs-dir 'C:\audit-runs'
```

On Linux, use `python3.14 -m venv .venv`, then run the same pip and audit commands with `.venv/bin/python` in place of `& $python` and local paths.

Use `python`, `rust` or `mixed`. Edit [scope](scope.example.json) outside the target. Keep keys, nesting and true provenance.
Store runs outside target and protected paths. Elsewhere use absolute `audit.py`.
If a directory scan fails, restore access and rerun.

## Declare scope values

Use relative paths/globs; supply absolute file paths for `readable_external`.
Declare entrypoint `kind` as `executable`, `library`, `test`, or `resource`; list configuration IDs in `configs`.
Supply configurations with unique `id`, `facts`, and `tests`.
Allow string facts `python_version`, `rust_edition`, `target`, `platform`; use distinct string-array `features`.
Supply tests with unique `id`, exact string-array `argv`, and relative `cwd`.
Supply `protected` entries with `path`, nonempty `provenance`, and `kind` of `external` or `history`.
Supply `readable_external` entries with absolute `path` and nonempty `provenance`; preserve original locations.
Supply `embedded_prose` entries with `path`, inclusive integer `start_line`/`end_line`, and `role` of `prompt` or `documentation`.
Select `markdown-reference`, `file-hardlink`, or both in `pointer_forms`.

## Complete the agent loop

Inspect findings. Execute declared tests separately. Record actual transcripts and file reviews per configuration.
Confirm `baseline_frozen` before repairs. Preserve assertions, protected sources and behavior.
Verify, rerun tests, submit candidate evidence and verify again. Hand off the snapshot, ledger, exclusions and contracts only after success.

Set `$run` to the issued ledger path:

```powershell
$run = 'C:\audit-runs\RUN\run.jsonl'
Get-Content -Raw 'C:\evidence.json' | & $python -B audit.py record --compact --run $run
& $python -B audit.py verify --summary --run $run
```

Inspect `compliance_status`, `cleanup_status`, category deltas, `run.jsonl`, and bounded `SUMMARY.md`.
Check [completion gates](AGENTS.md) before handoff.

## Choose one output format

Choose one flag for audit, record or verify, including recovery. Omit flags for original JSON.
Use `--summary` for gates, counts and rule status. Expect no individual findings or detailed lists.
Use `--compact` for lossless review. Check `view` before decoding. Expect full output without a view on ambiguous finding IDs.
Resolve `evidence_request_ids` against pending findings by `finding_id` in order.
For each pending or resolved finding with `manifest_refs`, collect zero-based entries from `manifests` in order.
Restore that list as `observed` for null `manifest_field`. Otherwise restore the named field inside `observed`.
Keep indexes response-local. Inspect all required items.

## Read a saved review

Save UTF-8 JSON outside the target on the original operation. Use `--packed` for shared columns and zero-based request positions. Check the returned view for fallback. Keep the complete file. Run these read-only examples against packed-v1 or compact-v1 responses.

```text
python -B views.py result.json --rule REQ-01
python -B views.py result.json --finding FINDING_ID
python -B views.py result.json --stat assertions
python -B views.py result.json --unpack
```

Unpack restores compact-v1. Use --pack to convert an existing compact response. A partial-v1 slice retains recorded gates and original manifest indexes as string keys. It cannot establish current verification or complete coverage.
Optional reference profiles are separate from the audit. Run `python -B views.py PROFILE_DIRECTORY --profiles` on the original handoff or an exact relocated copy. The supplied directory must contain MEASURE_CODE.md, MEASURE_REPO.md and MEASURE_DOCS_AND_GATES.md. Preserve source bytes and provenance. Stop if any pinned SHA-256 differs.

## Recover or relocate

Keep the guard file beside its ledger; preserve recovery parents unchanged.
Recover into a fresh directory:

```powershell
& $python -B audit.py verify --run $run --recover-to 'C:\audit-runs\RECOVERY'
```

Start another run when its original baseline never completed.
Install Python 3.14 and [pinned dependencies](requirements.txt) in an external virtual environment when relocating.
Defer compiler installation until actual Rust tests.
