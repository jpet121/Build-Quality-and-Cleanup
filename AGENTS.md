# Operate Build Quality and Cleanup

Follow [all 35 requirements](REQUIREMENTS.md). Keep uncertainty incomplete and incompatible obligations explicit.
Start after working-build tests pass. Finish before final verification and delivery.
For startup, scope, recovery, installation or format details consult [workflow](README.md).
For maintenance consult [module map](README.md#navigate-responsibilities).
For evidence submission follow [protocol](PROTOCOL.md).

## Check current results

Prefer `verify --run <ledger> --summary` for current gate checks. Verification appends events.
Use the saved SUMMARY.md for read-only orientation. Never infer completion from it.
Select `--compact` for complete review data. Keep large JSON outside context and inspect relevant fields locally.
Omit both flags for the original format. Never repeat a write just to change views.
Treat exit 3 as invalid input, 2 as incomplete or conflicting, 1 as violations and 0 as verification pass.
Require explicit verification, compliance_status=pass and cleanup_succeeded=true for BUILD.

## Review and report

Run [CLI tests](tests/test_cli.py) in isolated scratch. Run project tests separately. Never execute or repair inspected code through audit commands.
Review every file and complete manifest. Submit actual provenance for all requested rules.
Preserve required callbacks, substantive boundaries and approved class policy. Report uncertainty and conflicts honestly.
Show the actual dashboard inline. Retain ledger and summary. Separate fixtures from owner results.
Compare category bytes, lines, files, duplicates, limits, assertions, tests and unresolved duties.

## Preserve contracts and measure cleanup

Use the selected measurement profiles from the requirements handoff.
Check MEASURE_CODE.md, MEASURE_REPO.md and MEASURE_DOCS_AND_GATES.md against their approved versions.
Keep dependent checks unverified if a required profile is unavailable.
Freeze actual original tests and contracts before repair. Preserve assertions from intake.
After edits rerun verification and tests. Submit current reviews. Explain baseline reuse only for identical snapshots.
Preserve protected identities and locations, debug values, counts, provenance, run associations, partial ledgers and immutable recovery parents.
Keep indexed and tested bytes consistent. Identify untracked observations. Claim neither rewritten history nor commit readiness.
Apply REQ-35 against frozen categories. Reduce implementation, documentation and total bytes including tests. Disclose line and file growth.
Classify mixed modules as implementation. Declare standalone test entrypoints. Reject cosmetic edits, relocated implementation and weakened contracts.
Distinguish verification-only passes and missing baselines.
