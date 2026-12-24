# Define repository measurements

Treat these definitions as author recommendations for review; preserve every owner threshold.

## Compare file content — M05

- Compare raw bytes for exact duplicates across every in-scope file type.
- Confirm byte equality after grouping by a content hash.
- Compare near-duplicates across all in-scope decodable text files, including code, tests, prompts, and documentation.
- Include extensionless text; report unrecognized encodings or unsupported file formats as unverified.
- Recommend raw byte-sequence similarity when either input is nontext; apply the same symmetric ratio and strict threshold.
- Decode text losslessly; normalize line endings only and preserve case, indentation, blank lines, and content.
- Define matched lines using the difflib.SequenceMatcher reference algorithm with isjunk=None and autojunk=False.
- Permit equivalent implementations; preserve reference results without requiring Python as the product language.
- Calculate 2M divided by the combined line count, where M counts matched lines.
- Evaluate both argument orders and use the larger ratio to make the project result symmetric.
- Treat two empty files as exact duplicates; keep exact-duplicate and near-duplicate findings distinct.
- Compare the full-precision ratio against 0.80; flag strictly greater values without rounding the decision.
- Keep the analyzer library and implementation language unselected; match the agreed metric through acceptance fixtures.
- Replace duplicate copies with resolvable references; update consumers and verify required behavior.
- Avoid replacing required executable modules with prose pointers that their runtime cannot consume.
- Avoid crossing protected source/history boundaries through moves, deletions, or content changes.
- Report an unresolved conflict when a consumer requires distinct identical files.

## Count depth and reachability — M06

- Resolve one selected project root before applying depth rules.
- Assign root-level files depth zero; count containing directories beneath that root.
- Accept a/b/c/file at depth three; flag a/b/c/d/file at depth four.
- Inventory documented entrypoints and build/test/package roots before finding orphaned files.
- Follow resolved documentation links, imports, configuration references, resource paths, and packaging declarations transitively.
- Treat declared entrypoint files as roots; avoid requiring circular links to themselves.
- Preserve files required by verified conventions or actual runtime registration in the reference graph.
- Report unresolved dynamic references as unverified; avoid declaring their possible targets orphaned without evidence.
- Avoid treating an automatically generated all-files index as proof that every file serves a useful purpose.

## Identify committed exhaust — M07

- Recommend treating version-control-index entries as committed-scope candidates, including staged additions.
- Distinguish tracked, staged, untracked, and ignored files in reported evidence.
- Assess the proposed indexed tree; distinguish it from HEAD history and unstaged working changes.
- Propose no history rewriting; retain the index-based definition as an operational recommendation for review.
- Report committed-status checks as unverified in projects without supported version-control evidence.
- Flag indexed __pycache__ content, .log files, and fragmented DBG-*.json records.
- Preserve every debug record's values, identity, provenance, and run association during consolidation.
- Keep one parseable JSONL stream per run; avoid combining unrelated runs or silently deduplicating distinct events.
- Report ambiguous run identity or colliding records as unresolved.
- Apply the remaining depth, duplication, and orphan rules to the retained in-scope records.

## Establish scope — M10

- Inventory maintained first-party code, tests, prompts, and documentation before assessment.
- Identify external sources and historical records by provenance and role; avoid trusting directory names alone.
- Preserve protected bytes and original locations unless separately authorized to change them.
- Report all exclusions and their reasons; avoid using exclusions to hide maintained failing files.
- Keep the chosen Python/Rust language scope distinct from physical repository scope.
- Report unexpected maintained code in an unselected language; avoid claiming full-repository code compliance for that mode.
- Read linked external content only within the selected scope; avoid changing content outside the selected root.

## Plan boundary evidence

- Supply exact duplicates, 80% similarity, above-80% similarity, empty files, binary inputs, and argument-order-sensitive pairs.
- Supply tracked/untracked exhaust, protected sources, convention-loaded assets, broken pointers, and unresolved dynamic references.
- Verify depth boundaries, unchanged protected files, valid JSONL records, and behavior-preserving consumers.

## Resolve pointer identity and traversal

- Inventory path entries as regular content objects or explicit pointer artifacts; record the distinction in findings.
- Resolve supported pointers to canonical targets; compare each canonical content object once rather than dereferencing aliases as duplicate copies.
- Treat a verified hardlink identity as one content object only when the selected pointer mechanism supports it.
- Assess pointer artifacts for their applicable depth, reference, validity, and documentation rules; do not hide their existence.
- Detect cycles, broken targets, and unsupported pointer forms; report failed or unverified resolution rather than silently skipping them.
- Follow external/protected targets only when explicitly included as readable scope; preserve their bytes and locations.
- Avoid changing protected targets through an alias and avoid unbounded traversal beyond the declared readable scope.
- Verify required consumers against the chosen pointer mechanism; select supported mechanisms during solution selection.
- Supply a valid pointer, a broken pointer, a reference cycle, an alias pair, and an outside-root target.
- Preserve directory-depth measurements for the visible pointer path; avoid treating its target's outside path as another project subtree.

## Bind the assessed snapshot

- Identify exact content bytes, inventory, configuration, and version-control state for every assessment and executed test.
- Select the candidate tree whose cleanup result is being certified; distinguish HEAD, index, and working-tree states.
- Combine checks only when they assess that candidate tree or provide a verified byte/configuration equivalence relationship.
- Mark mismatched or stale snapshots unverified; withhold aggregate completion even when each isolated check reports a pass.
- Add fixtures for clean index versus dirty working tree and tested working changes versus older staged code.
