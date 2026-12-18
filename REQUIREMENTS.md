# Preserve the Build Quality and Cleanup contract

Apply these requirements to maintained code, tests, prompts, and documentation.
Preserve the owner-approved class policy and every numeric threshold.
Keep useful behavior and necessary meaning intact.

| ID | Obligation |
| --- | --- |
| REQ-01 | Eliminate dead code. |
| REQ-02 | Eliminate unused arguments. |
| REQ-03 | Remove unnecessary single-implementation abstractions; retain substantive behavior, invariants, and necessary boundaries. |
| REQ-04 | Remove unnecessary pure forwarding wrappers. |
| REQ-05 | Limit functions to 40 physical lines, including decorators, attributes, comments, and blanks. |
| REQ-06 | Limit callable nesting to 3. |
| REQ-07 | Limit cyclomatic complexity to 8 under the approved counting profile. |
| REQ-08 | Inline helpers below 25 lines unless reused at least 3 distinct resolved times. |
| REQ-09 | Inline modules below 25 lines unless referenced by at least 3 distinct resolved consumers. |
| REQ-10 | Preserve original Python test assertions and obtain passing actual results. |
| REQ-11 | Preserve every applicable REQUIREMENTS.md assertion and its meaning. |
| REQ-12 | Eliminate exact duplicate content objects after confirming byte equality. |
| REQ-13 | Eliminate near-duplicate pairs scoring strictly above 80% under symmetric SequenceMatcher similarity. |
| REQ-14 | Replace copies with supported path pointers; verify identity, consumers, resolution, and protected aliases. |
| REQ-15 | Limit containing-directory depth to 3 beneath the project root. |
| REQ-16 | Eliminate orphans through actual entrypoint and reference reachability. |
| REQ-17 | Eliminate indexed __pycache__ and .pyc artifacts. |
| REQ-18 | Eliminate indexed .log files. |
| REQ-19 | Consolidate fragmented indexed DBG-*.json records into one lossless JSONL stream per run. |
| REQ-20 | Limit each prompt or documentation file to 120 physical lines. |
| REQ-21 | Limit sentence-equivalent prose units to 20 lexical words. |
| REQ-22 | Use imperative active voice in natural-language prose. |
| REQ-23 | Eliminate narrative filler. |
| REQ-24 | Eliminate hedging while preserving factual constraints and necessary uncertainty. |
| REQ-25 | Eliminate redundant narration of code-enforced rules while preserving necessary user decisions. |
| REQ-26 | Support Python, Rust, and mixed modes; inspect Markdown/text in every mode. |
| REQ-27 | Inspect maintained sources; preserve protected bytes, identities, provenance, and original locations. |
| REQ-28 | Produce stable rule IDs, source locations, observations, targets, evidence kinds, and statuses. |
| REQ-29 | Use findings, coding-agent repairs, and rechecks for version one. |
| REQ-30 | Withhold completion until current hard-target and contract verification succeeds. |
| REQ-31 | Distinguish unverified checks from passed checks. |
| REQ-32 | Operate as a separate post-build step before final verification and delivery. |
| REQ-33 | Preserve applicable Rust tests, assertion meaning, and actual execution coverage. |
| REQ-34 | Preserve useful code behavior, required boundaries, and necessary document meaning. |
| REQ-35 | Separate code, tests, docs, and other totals; require substantive code/docs reductions and positive net savings for cleanup. |

Follow [agent duties and measurement boundaries](AGENTS.md).
Before starting an audit consult [workflow](README.md).
For evidence follow [protocol](PROTOCOL.md).
