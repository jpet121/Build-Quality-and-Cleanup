import argparse
from operator import itemgetter
import json
from pathlib import Path
import sys
import uuid

sys.dont_write_bytecode = True

from common import digest, inside, issue, require, strict_json
from engine import assess
from evidence import baseline_pending, evaluate, review_keys, validate_event
from scope import validate_plan
from storage import (
    original_contract,
    overall_status,
    append_event,
    guard,
    latest,
    load_events,
    original_baseline,
    read_run,
    summarize,
)


def start_run(arguments):
    root = Path(arguments.project).resolve()
    plan = validate_plan(strict_json(Path(arguments.scope).read_text(encoding="utf-8")), root)
    runs = Path(arguments.runs_dir).resolve()
    require(not inside(runs, root), "Run output must be outside the inspected project")
    require(
        not any(inside(runs, item["path"]) for item in plan["readable_external"]),
        "Run output intersects protected readable content",
    )
    snapshot, identifier, findings, stats = assess(root, arguments.mode, plan)
    destination = runs / ("run-" + uuid.uuid4().hex[:16])
    destination.mkdir(parents=True, exist_ok=False)
    ledger = destination / "run.jsonl"
    with guard(ledger):
        events = []
        append_event(
            ledger,
            events,
            "plan",
            {
                "project": str(root),
                "mode": arguments.mode,
                "plan": plan,
            },
        )
        append_event(ledger, events, "snapshot", {"id": identifier, "value": snapshot})
        append_event(
            ledger,
            events,
            "assessment",
            {"snapshot_id": identifier, "findings": findings, "stats": stats},
        )
        pending, resolved = evaluate(snapshot, identifier, findings, stats, events, None)
        return summarize(ledger, identifier, pending, stats, resolved)


def record_evidence(arguments):
    ledger, _, _, _ = read_run(arguments.run)
    value = strict_json(sys.stdin.read())
    values = value if type(value) is list else [value]
    require(values, "Empty evidence batch")
    with guard(ledger):
        events, _ = load_events(ledger)
        _, snapshot, identifier, findings, stats = inspect_run(events)
        baseline = original_baseline(events)
        original = original_contract(events)["snapshot_id"]
        require(
            baseline is not None or identifier == original,
            "Stale original baseline; complete evidence before repairs",
        )
        available = review_keys(snapshot, identifier, findings, baseline)
        for value in values:
            validate_event(value, snapshot, identifier, available, stats, baseline)
        for value in values:
            append_event(ledger, events, value['kind'], value)
        if baseline is None and not baseline_pending(snapshot, identifier, findings, stats, events):
            append_event(ledger, events, 'baseline', {'snapshot_id': identifier, 'assertions': stats['assertions'],
                                                    'debug_records': stats['debug_records']})
            baseline = original_baseline(events)
        pending, resolved = evaluate(snapshot, identifier, findings, stats, events, baseline)
        if overall_status(pending) == "pass":
            pending.append(issue('REQ-30', '@project', 'verification required', 'explicit verify completion',
                                 'Run verify to issue the current completion decision', status="unverified"))
        return summarize(
            ledger,
            identifier,
            pending,
            stats,
            resolved,
            accepted={"kind": value["kind"], "count": len(values), "evidence_kind": "agent-supplied"},
        )


def verify_run(arguments):
    if arguments.recover_to:
        return recover_run(arguments)
    ledger, _, _, _ = read_run(arguments.run)
    with guard(ledger):
        events, _ = load_events(ledger)
        _, snapshot, identifier, findings, stats = inspect_run(events)
        append_event(ledger, events, "snapshot", {"id": identifier, "value": snapshot})
        baseline = original_baseline(events)
        pending, resolved = evaluate(snapshot, identifier, findings, stats, events, baseline)
        append_event(
            ledger,
            events,
            "assessment",
            {"snapshot_id": identifier, "findings": pending, "stats": stats},
        )
        code, result = summarize(ledger, identifier, pending, stats, resolved)
        if code == 0:
            append_event(
                ledger,
                events,
                "completion",
                {
                    "snapshot_id": identifier,
                    "status": "pass",
                    "cleanup_succeeded": result["cleanup_succeeded"],
                },
            )
        return code, result


def recover_run(arguments):
    original, _, _, _ = read_run(arguments.run, partial=True)
    destination = Path(arguments.recover_to).resolve()
    with guard(original):
        raw = original.read_bytes()
        events, prefix = load_events(original, partial=True)
        baseline = original_baseline(events)
        require(baseline is not None, 'Recovery needs a complete original baseline, never repaired-source recapture')
        proof = next(item['payload'] for item in baseline['origin_events']
                     if item['kind'] == 'assessment' and item['payload']['snapshot_id'] == baseline['snapshot_id'])
        require(not baseline_pending(baseline['snapshot'], baseline['snapshot_id'], proof['findings'],
                                     proof['stats'], baseline['origin_events']), 'Original baseline evidence is incomplete')
        plan, snapshot, identifier, findings, stats = inspect_run(events)
        require(not inside(destination, plan['project']), 'Recovery output must be outside the project')
        require(not destination.exists(), 'Choose a fresh recovery directory')
        require(original.read_bytes() == raw, 'Recovery parent changed while reading')
        destination.mkdir(parents=True, exist_ok=False)
        ledger = destination / 'run.jsonl'
        with guard(ledger):
            recovered = []
            append_event(ledger, recovered, 'plan', plan)
            append_event(ledger, recovered, 'recovery', {
                'parent': str(original), 'full_sha256': digest(raw), 'prefix_length': prefix,
                'prefix_sha256': digest(raw[:prefix]), 'baseline_event_hash': baseline['event_hash'],
            })
            append_event(ledger, recovered, 'snapshot', {'id': identifier, 'value': snapshot})
            pending, resolved = evaluate(snapshot, identifier, findings, stats, recovered, baseline)
            append_event(ledger, recovered, 'assessment', {'snapshot_id': identifier, 'findings': pending, 'stats': stats})
            code, result = summarize(ledger, identifier, pending, stats, resolved)
            result["recovered_from"] = str(original)
            return code, result


def response_view(result, summary):
    """Project a completed result without changing evidence, gates or ledger contents."""
    view = result.copy()
    requests = view.pop("evidence_requests")
    if summary:
        view["view"] = "summary-v1"
        view["request_count"] = len(requests)
        view["finding_count"] = len(view.pop("findings"))
        view.pop("resolved_findings")
        counts = {}
        stats = view["stats"].copy()
        for key, value in view["stats"].items():
            if isinstance(value, list):
                counts[key] = len(stats.pop(key))
        return dict(view, stats=stats, detail_counts=counts)
    # A single ambiguous identifier makes ID-based selection unsafe.
    ids = list(map(itemgetter("finding_id"), result["findings"] + result.get("resolved_findings", [])))

    if len(ids) != len(set(ids)):
        return result
    view.update(view="compact-v1", evidence_request_ids=list(map(itemgetter("finding_id"), requests)))
    pool = {}
    for name in ("findings", "resolved_findings"):
        view[name] = [pack_finding(item, pool) for item in result[name]]
    view["manifests"] = list(map(itemgetter(1), pool.values()))
    return view


def pack_finding(item, pool):
    """Keep ordered per-rule selections. Scope each shared item to its source path."""
    observed = item["observed"]
    field = None
    if isinstance(observed, dict):
        for key in ("callables", "passages"):
            if key in observed:
                field = key
                break
        observed = observed.get(field)
    if not isinstance(observed, list):
        return item

    refs = []
    for entry in observed:
        key = (item["path"], json.dumps(entry, sort_keys=True, ensure_ascii=False))
        index, _ = pool.setdefault(key, (len(pool), entry))
        refs.append(index)
    packed = dict(item, manifest_field=field, manifest_refs=refs)
    if field is None:
        del packed["observed"]
    else:
        packed["observed"] = item["observed"].copy()
        del packed["observed"][field]
    return packed


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(exit_on_error=False)
    commands = parser.add_subparsers(dest="command", required=True)
    audit = commands.add_parser("audit", exit_on_error=False)
    audit.add_argument("--project", required=True)
    audit.add_argument("--mode", choices=("python", "rust", "mixed"), required=True)
    audit.add_argument("--scope", required=True)
    audit.add_argument("--runs-dir", required=True)
    record = commands.add_parser("record", exit_on_error=False)
    record.add_argument("--run", required=True)
    verify = commands.add_parser("verify", exit_on_error=False)
    verify.add_argument("--run", required=True)
    verify.add_argument("--recover-to")
    for command in (audit, record, verify):
        views = command.add_mutually_exclusive_group()
        views.add_argument("--packed", action="store_true", help="Share columns and use response-local request rows")
        views.add_argument("--compact", action="store_true", help="Share manifests and return request IDs")
        views.add_argument("--summary", action="store_true", help="Show gates and counts without review details")
    try:
        arguments = parser.parse_args()
        code, result = {"audit": start_run, "record": record_evidence, "verify": verify_run}[
            arguments.command
        ](arguments)
        if arguments.packed or arguments.compact or arguments.summary:
            result = response_view(result, arguments.summary)
            if arguments.packed:
                from views import pack
                result = pack(result)
            print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
        else:
            print(json.dumps(result, ensure_ascii=False))
        return code
    except (ValueError, argparse.ArgumentError, OSError, KeyError, TypeError) as error:
        print(json.dumps({"error": str(error)}))
        return 3


def inspect_run(events):
    plan = latest(events, "plan")
    require(plan is not None, "Ledger has no plan")
    return plan, *assess(plan["project"], plan["mode"], plan["plan"])


if __name__ == '__main__':
    raise SystemExit(main())
