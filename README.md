# Build Quality and Cleanup

Audit Python and Rust projects and check cleanup claims against a saved baseline.

Run the working project's tests first. Read [agent duties](AGENTS.md) and [requirements](REQUIREMENTS.md).
Keep this tool, its environment, scope and results outside the inspected project.
Use Git and Python 3.13 or 3.14. Create a virtual environment and activate it.

```sh
python -m pip install --only-binary=:all: -r requirements.txt
```

Check the measurement profiles and run the tests.

```sh
python -B views.py profiles --profiles
python -B -m unittest discover -s tests -v
```

## Freeze the starting point

Adapt [the scope](scope.example.json) to your project. Include every maintained path, protected record,
entrypoint, configuration and test. Declare standalone tests as tests. Choose python, rust or mixed.
Use actual command arguments and working directories. Keep protected files in place.

```sh
python -B audit.py audit --project PROJECT --mode python --scope SCOPE.json --runs-dir RUNS
```

Submit evidence, then verify the same ledger.

```sh
python -B audit.py record --run LEDGER
python -B audit.py verify --run LEDGER --summary
```

Replace LEDGER with the emitted run.jsonl path. Feed [evidence](PROTOCOL.md) to record on standard input.
Run declared commands separately. Inspect each requested source and preserve real transcripts.
Resolve missing information and check baseline_frozen before editing. A stale initial snapshot requires a fresh audit.
Keep every ledger and its parents. Use SUMMARY.md for read-only orientation.

## Check a change

Run verify again after editing. Supply current test results and reviews for changed snapshots.
Omit --summary for details. Use --compact or --packed for saved views. Run python views.py --help for selectors.
Verification appends events. Exit 3 means invalid input, 2 means incomplete or conflicting evidence,
1 means violations and 0 means the requested gate passed.
For delivery require a fresh verify with compliance_status pass and cleanup_succeeded true.
An unchanged project can pass verification alone. Check category bytes, lines, files and remaining findings.

## Recover interrupted writes

Keep the original unchanged. With a complete frozen baseline, run
`python -B audit.py verify --run LEDGER --recover-to NEW_DIRECTORY`.
Use a fresh destination outside the project. Continue with the returned child ledger.
Keep the parent at its original location. The reader checks its complete hash and verified prefix.
Expect renewed requests when earlier reviews no longer match. Without a frozen baseline,
restore the starting project and start a new audit. Never truncate a damaged ledger.

## Navigate responsibilities

audit.py handles commands and results. storage.py manages locking, events and recovery.
scope.py captures inputs. engine.py coordinates repo_checks, code_checks and text_checks.
python_syntax and rust_checks inspect language structures. evidence.py binds testimony to requests.
contracts.py compares the original obligations and size groups. common.py validates shared data.
views.py reads saved results and checks the pinned profiles.
