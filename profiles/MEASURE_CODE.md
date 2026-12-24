# Define code measurements

Use these author-recommended definitions for requirements review.
Keep owner thresholds fixed; obtain review before adopting this measurement profile as final.
Apply the selected Python/Rust mode and the explicit maintained-file inventory.

## Count physical lines — M01

- Count physical lines, including blank lines, comments, and docstrings.
- Count an empty file as zero lines; avoid counting a final newline as an extra line.
- Start a function at its first attached decorator or outer attribute.
- End at its final body line; include its full signature and body span.
- Count nested function source lines within the containing function's physical span.
- Measure each nested callable separately for its own limits.
- Identify each Python module by its import identity; count all physical lines in its source file.
- Identify Rust modules by crate, configuration, and module path; cover crate roots, file-backed modules, and inline modules.
- Count all physical lines in a file-backed Rust module's source; count nested modules independently as well.
- Count inline Rust modules from their first attached attribute through their closing brace, including declaration and body.
- Apply these identities and spans to package initialization files and supported nested module forms; add no size exemption.
- Accept function length 40; flag 41.
- Apply the inlining rule below 25 lines; do not apply it at exactly 25.
- Reject blank-line padding, declaration compression, or renaming used solely to hide a violation.

## Resolve use and reachability — M02

- Define a helper as a callable supporting another callable rather than a declared external entrypoint.
- Count distinct resolved use sites across maintained project files; avoid counting repeated executions of one site.
- Count resolved calls and callback registrations as callable use sites.
- Count resolved importing or referencing modules as module use sites; count each distinct consuming module identity once.
- Resolve reexports and qualified paths to the actual module identity; avoid counting repeated names as independent consumers.
- Cover methods, imports, aliases, qualified calls, and supported runtime registration.
- Declare executable, test, library, plugin, and framework entrypoints before identifying dead code.
- Identify dead definitions through reachability from those roots; include unreachable executable statements.
- Define an argument slot as a declared parameter position or receiver, including variadic and destructured forms.
- Count a slot as used when its value or at least one bound component is read or meaningfully forwarded.
- Flag fully ignored slots, anonymous Rust underscores, unused receivers, and unused variadic captures.
- Report unused destructured components separately; avoid calling a partly used argument wholly unused.
- Inspect Python positional-only, keyword-only, variadic, receiver, and tuple-value usage alongside Rust patterns and receivers.
- Distinguish required signature obligations from value use; record conflicts without an automatic trait/callback exemption.
- Avoid treating a leading underscore as proof that an argument is used.
- Report required callback-signature conflicts instead of breaking required signatures to remove an argument.
- Preserve unresolved dynamic behavior as unverified; never certify it from a text-name count.
- Accept short helpers/modules with at least three resolved uses; require inlining below that count.
- Keep target-language tests in scope; add no implicit test or initialization-file exemption.

## Remove unnecessary abstraction — M03

- Recommend removing a sole-implementation abstraction when it adds no distinct behavior, invariant, required boundary, or framework contract.
- Recommend removing a wrapper that merely forwards arguments/results without a required responsibility.
- Preserve a substantive parser, validator, stateful domain object, or required integration boundary.
- Examine actual responsibilities and consumers; never infer uselessness from method count or implementation count alone.
- Apply the owner-selected responsibility policy from SRC-007 and OWN-007; preserve its attribution and prior proposal history.
- Assess actual responsibilities and evidence under that selected policy; add no numeric waiver.
- Treat useful wrappers violating another numeric rule as conflicts; avoid inventing a numeric exemption.

## Count nesting and complexity — M04

- Start callable nesting at zero; ignore its declaration and outer body container.
- Add one nesting level for each enclosing control-flow construct.
- Treat chained elif/else-if arms as siblings; treat else arms at their associated conditional's level.
- Count loops, conditional expressions, exception handlers, match bodies, comprehensions, and resource-management bodies.
- Count each comprehension generator as a loop; avoid counting each match arm as another nested match.
- Reset the nesting calculation at nested callables; assess each callable separately.
- Define complexity as one plus the branch increments below; exclude nested callable bodies from the parent's total.
- Add one for each if/elif/if-let condition, conditional expression, or loop with a continuation condition.
- Add one for each for-loop or comprehension generator and each comprehension filter.
- Add one per exception handler, including except-star; count a tuple of exception types as one handler.
- Add one per short-circuit boolean operator; assess additional refutable let-chain patterns as additional decisions.
- Add max(0, N minus one) for a match with N arms; count each guard as one additional decision.
- Add one for each Rust question-mark error-propagation expression and let-else branch.
- Count boolean operators inside conditions separately; avoid adding another branch merely for an else arm.
- Add no branch for an unconditional loop, return, break, continue, await, finally, or plain resource-management construct.
- Add no branch solely for assert, declaration, or alternative patterns within one match arm; count their contained boolean operators.
- Cover functions, methods, closures, and asynchronous callables; report unsupported macro-generated bodies as unverified.
- Accept nesting three and complexity eight; flag nesting four and complexity nine.

## Plan boundary evidence

- Supply 24/25-line helpers with two/three uses and verify all four combinations.
- Supply 40/41-line functions, depths three/four, and complexities eight/nine.
- Supply nested callables; verify separate complexity and nesting totals without changing physical span rules.
- Supply false-positive class examples and required callbacks; preserve useful behavior and expose genuine conflicts.

## Bind supported configurations

- Inventory the selected project's declared supported configurations, targets, features, optional entrypoints, and platform variants.
- Use project evidence and actual support declarations; require no invented product platform or theoretical feature combination.
- Resolve reachability, module identity, argument usage, and test evidence within the applicable declared configuration set.
- Report a definition used only in a supported feature profile as reachable within that profile.
- Report missing applicable configuration evidence as unverified; avoid treating a default-profile pass as universal compliance.
- Identify configuration coverage and remaining limits in each relevant finding and completion result.
- Add feature-gated Rust use and Python optional-entrypoint fixtures to the planned acceptance evidence.
- Add Rust inline-module spans at 24/25 lines with two/three distinct consuming-module identities.
- Add anonymous, destructured, and receiver-argument fixtures; preserve required signature conflicts explicitly.

## Apply the selected class policy

- Preserve the owner's initial wording in SRC-001; use SRC-007 to resolve its class/wrapper interpretation.
- Remove unnecessary sole-implementation layers and forwarding wrappers; retain substantive behavior, required invariants, and necessary boundaries.
- Record evidence for a retained responsibility; never infer useful behavior solely from implementation or method count.
- Preserve required behavior and every numeric target under either choice; report irreconcilable conflicts explicitly.
