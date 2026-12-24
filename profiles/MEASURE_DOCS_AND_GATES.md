# Define prose measurements and completion gates

Treat these definitions as author recommendations for review; preserve every hard target.

## Preserve contracts — M08

- Enter this step after obtaining a working build and passing baseline tests.
- Report a failed or unavailable baseline before attributing regression status to cleanup.
- Inventory test commands, assertion identities, governing requirements, and planned acceptance evidence before repairs.
- Preserve existing assertion meaning; reject deletion, weakening, disabling, skipping, or relabeling used to obtain a pass.
- Preserve all original Python test_*.py and REQUIREMENTS.md obligations.
- Recommend preserving Rust tests and assertions under the confirmed Rust modes and maintained-test scope.
- Recheck selected-project tests, preserved contracts, and all hard metrics after agent changes.
- Bind results to exact candidate bytes, supported configuration coverage, and the assessed version-control state.
- Require a coherent candidate snapshot or verified content/configuration equivalence before combining metrics and test evidence.
- Mark affected checks stale after subsequent changes; do not equate a shared HEAD identifier with identical tested bytes.
- Record residual violations and incomplete checks even when unrelated tests pass.
- Mark success only after obtaining current passing evidence for every applicable obligation.

## Measure document length and sentences — M01/M09

- Count all physical lines in prompt/document files, including headings, blank lines, tables, and fenced examples.
- Accept 120 lines; flag 121.
- Measure natural-language text in headings, lists, tables, captions, quotations, and paragraphs.
- Distinguish syntax, identifiers, URLs, literal commands, formulas, and code examples from natural-language sentences.
- Measure prose inside a code comment or string when it serves a prompt or documentation role.
- Use Unicode letter/mark/number runs as word tokens; retain internal ASCII/U+2019 apostrophes and U+002D/U+2010/U+2011 hyphens.
- Treat other Unicode dashes as separators; count decimal digit groups joined by periods as one numeric token.
- Count identifiers and numbers used within prose; treat an authentic inline code span or bare URL as one syntactic token.
- Replace Markdown link syntax with its visible label before prose tokenization; count the label's words normally.
- Treat natural-language quotations as prose regardless of code formatting; avoid using formatting to hide long sentences.
- Split sentences at periods, exclamation marks, or question marks outside protected syntax; combine adjacent terminal punctuation as one boundary.
- Protect authentic URL/code spans and decimal periods before splitting.
- Protect these case-insensitive abbreviations as atomic tokens: e.g., i.e., Mr., Mrs., Ms., Dr., Prof., vs., etc.
- Keep the abbreviation list fixed for this profile; assess its final period as protected even at a block end.
- Preserve an unpunctuated remainder as a sentence-equivalent unit; do not split at an em dash or semicolon.
- Treat an unpunctuated prose block, heading, list item, or table cell as one sentence-equivalent unit.
- Join visual wrapping within a prose block before measuring its sentence length.
- Accept 20 words; flag 21.
- Use the literal token and unit fixtures in ACCEPTANCE_EXAMPLES.md; preserve the exact 20/21 boundary.
- Require evidence-backed semantic evaluation in each document language; mark unsupported language judgments unverified rather than out-of-scope.

## Judge prose meaning — M09

- Require imperative active prose within the agreed natural-language scope; avoid deleting necessary facts to satisfy grammar checks.
- Replace filler with direct task content; identify the removable passage and explain why it adds no necessary meaning.
- Flag hedging that substitutes vague confidence language for an actionable rule.
- Preserve actual conditions, uncertainty evidence, unresolved status, and contract exceptions; phrase them directly.
- Identify restated code-enforced rules using a locator to the actual enforcement and repeated passage.
- Distinguish necessary operator instructions, error explanations, and contract assertions from redundant implementation narration.
- Require an evidence-backed agent judgment for semantic checks; label unsupported judgments unverified.
- Avoid certifying semantic prose rules through keywords or sentence length alone.
- Preserve source meaning and contract evidence when compressing documentation.

## Apply the separate workflow step — M11

- Run Build Quality and Cleanup after a working build passes baseline tests.
- Produce findings; let the AI coding agent repair; rerun assessment until obligations pass or a concrete conflict blocks progress.
- Pass the cleaned result and current evidence to final verification, then delivery.
- Keep human-workflow design as a distinct stage; use human judgment here for findings requiring it.
- Preserve pauses and scope limits; do not infer deployment authority from cleanup completion.

## Report clear outcomes

- Use pass for a verified applicable obligation and fail for an evidenced violation.
- Use unverified for missing evidence and conflict for obligations that cannot currently be satisfied together.
- Use out-of-scope only with the recorded scope reason; never count it as a pass.
- Include rule ID, source location, observed result, required target, supporting evidence, and repair context in each finding.
- Reopen affected findings after changes; retain unchanged evidence only with an explicit dependency reason.
- Keep machine measurements, agent judgments, test results, and owner decisions distinguishable.
- Stop repeating unchanged repairs when evidence shows no progress; report the unresolved cause.

## Plan ordinary and exception evidence

- Supply passing Python-only, Rust-only, and mixed-language fixtures with prose in every mode.
- Supply a new test failure, an unchanged baseline failure, missing tools, changed source bytes, and a stale result.
- Supply semantic false positives, factual uncertainty, long table sentences, and wrapped prose without punctuation.
- Require preserved meaning, current verification, and explicit blockers; claim no automatic semantic completeness.
