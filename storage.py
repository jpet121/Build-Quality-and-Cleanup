from contextlib import contextmanager
import os
from pathlib import Path

from common import canonical, digest, has_path_link, inside, keys, require, strict_json


def writable_output(path):
    path = Path(path)
    require(not has_path_link(path), "Output cannot traverse a symbolic link or junction")
    if path.exists():
        require(path.is_file() and path.stat().st_nlink == 1, "Output cannot alias another file")


def read_run(path, partial=False):
    raw_path = Path(path).absolute()
    writable_output(raw_path)
    ledger = raw_path.resolve()
    require(ledger.name == "run.jsonl", "Select a canonical run.jsonl ledger")
    events, prefix = load_events(ledger, partial=partial)
    require(
        bool(events) and events[0]["kind"] == "plan",
        "Ledger must begin with its authoritative plan",
    )
    plan = events[0]["payload"]
    keys(plan, ("project", "mode", "plan"))
    require(plan["mode"] in {"python", "rust", "mixed"}, "Invalid stored mode")
    require(not inside(ledger, plan["project"]), "Ledger/output must be outside inspected project")
    for external in plan["plan"]["readable_external"]:
        require(not inside(ledger, external["path"]), "Ledger overlaps protected readable content")
    writable_output(ledger.with_name("SUMMARY.md"))
    writable_output(ledger.with_suffix(".guard"))
    return ledger, events, prefix, plan


@contextmanager
def guard(ledger):
    path = Path(ledger).with_suffix(".guard")
    writable_output(path)
    with path.open("a+b") as stream:
        if path.stat().st_size == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream, fcntl.LOCK_UN)


def load_events(ledger, partial=False):
    raw = Path(ledger).read_bytes()
    events, prefix = [], 0
    lines = raw.splitlines(keepends=True)
    for index, line in enumerate(lines):
        if not line.endswith(b"\n"):
            require(partial, "Interrupted ledger tail; use --recover-to")
            require(index == len(lines) - 1, "Interrupted nonfinal ledger event")
            break
        value = strict_json(line.decode("utf-8"))
        require(type(value) is dict and "event_hash" in value, "Invalid ledger event")
        body = {key: item for key, item in value.items() if key != "event_hash"}
        require(value["event_hash"] == digest(body), "Ledger content/hash mismatch")
        require(value.get("sequence") == len(events), "Ledger sequence mismatch")
        previous = events[-1]["event_hash"] if events else "0" * 64
        require(value.get("previous_hash") == previous, "Ledger chain mismatch")
        require(value.get("version") == 1, "Unsupported ledger version")
        if events:
            require(value.get("run_id") == events[0]["run_id"], "Mixed run identities")
        events.append(value)
        prefix += len(line)
    return events, prefix


def append_event(ledger, events, kind, payload):
    writable_output(ledger)
    run_id = events[0]["run_id"] if events else Path(ledger).parent.name
    event = {
        "version": 1,
        "run_id": run_id,
        "sequence": len(events),
        "kind": kind,
        "payload": payload,
        "previous_hash": events[-1]["event_hash"] if events else "0" * 64,
    }
    event["event_hash"] = digest(event)
    with Path(ledger).open("ab") as stream:
        stream.write(canonical(event) + b"\n")
        stream.flush()
        os.fsync(stream.fileno())
    events.append(event)
    return event


def latest(events, kind, criteria=(), contains=()):
    for event in reversed(events):
        if event["kind"] != kind:
            continue
        payload = event["payload"]
        matches = True
        for key, choices in dict(criteria).items():
            value = payload
            for part in key.split("."):
                value = value.get(part)
            matches &= value in choices
        matches &= all(choice in payload.get(key, []) for key, choice in dict(contains).items())
        if matches:
            return payload
    return None


def original_baseline(events, ancestry=()):
    event = next((item for item in events if item["kind"] == "baseline"), None)
    if event is not None:
        context = original_contract(events)
        require(
            context["snapshot_id"] == event["payload"]["snapshot_id"],
            "Original baseline snapshot mismatch",
        )
        return {
            **context,
            **event["payload"],
            "event_hash": event["event_hash"],
            "origin_events": events[: event["sequence"] + 1],
        }
    reference = latest(events, "recovery")
    if reference is None:
        return None
    parent = Path(reference["parent"]).resolve()
    require(str(parent) not in ancestry, "Recovery parent cycle")
    raw = parent.read_bytes()
    require(digest(raw) == reference["full_sha256"], "Recovery parent bytes changed")
    require(
        digest(raw[: reference["prefix_length"]]) == reference["prefix_sha256"],
        "Recovery prefix changed",
    )
    previous, length = load_events(parent, partial=True)
    require(length == reference["prefix_length"], "Recovery prefix boundary changed")
    result = original_baseline(previous, ancestry + (str(parent),))
    require(result is not None, "Recovery original baseline missing")
    require(
        result["event_hash"] == reference["baseline_event_hash"],
        "Recovery original baseline changed",
    )
    require(parent.read_bytes() == raw, "Recovery parent changed while reading")
    return result


def render_summary(ledger, result):
    path = Path(ledger).with_name("SUMMARY.md")
    writable_output(path)
    stats = result['stats']
    cleanup = stats["cleanup"]
    lines = [
        "# Inspect cleanup results",
        "",
        f"- Read compliance: {result['compliance_status']}.",
        f"- Read cleanup: {result['cleanup_status']}.",
        f"- Read snapshot: {result['snapshot_id']}.",
        "- Inspect evidence in [the canonical ledger](run.jsonl).",
        "",
        "| Category | Before bytes | After bytes | Change |",
        "| --- | ---: | ---: | ---: |",
    ]
    before = cleanup.get("baseline", {}).get("groups", {})
    for name, current in stats["size_profile"]["groups"].items():
        old = before.get(name, {}).get("bytes")
        change = "Pending" if old is None else current["bytes"] - old
        lines.append(f"| {name} | {old if old is not None else 'Pending'} | {current['bytes']} | {change} |")
    lines += [
        "",
        f"- Inspect net byte change: {cleanup.get('net_bytes', 'Pending')}.",
        "",
        "",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


CODE_RULES = tuple(map("REQ-{:02}".format, range(1, 10)))
PROSE_RULES = tuple(map("REQ-{:02}".format, range(21, 26)))


def summarize(ledger, snapshot_id, findings, stats, resolved=(), **metadata):
    status = overall_status(findings)
    paths = stats.get("analyzed_code_paths", [])
    assertions = stats.get("assertions", [])
    applicability = dict.fromkeys(CODE_RULES, bool(paths))
    applicability.update(dict.fromkeys(PROSE_RULES, bool(stats.get("prose_units"))))
    applicability.update(
        {
            "REQ-11": any(a["kind"] == "requirement" for a in assertions),
            "REQ-20": bool(stats.get("documents")),
            "REQ-33": any(path.lower().endswith(".rs") for path in paths),
        }
    )
    applicability["REQ-35"] = stats["cleanup"]["changed"]
    compliance = overall_status([item for item in findings if item["rule_id"] != "REQ-35"])
    cleanup = stats["cleanup"]
    cleaned = all((status == "pass", cleanup["status"] == "eligible"))
    result = {
        "ledger": str(ledger),
        "snapshot_id": snapshot_id,
        "status": status,
        "findings": findings,
        "compliance_status": compliance,
        "cleanup_status": (
            "reduced" if cleaned else {"eligible": "review_pending"}.get(cleanup["status"], cleanup["status"])
        ),
        "cleanup_succeeded": cleaned,
        "stats": stats,
        "evidence_requests": [item for item in findings if item["status"] == "unverified"],
        "rule_inventory": rule_inventory(findings, resolved, applicability),
        "resolved_findings": list(resolved),
        "baseline_frozen": "baseline_snapshot_id" in cleanup,
        "baseline_snapshot_id": cleanup.get("baseline_snapshot_id"),
        "resolved_evidence": len(resolved),
    }
    require(not metadata.keys() & result.keys(), "Metadata overrides protected result fields")
    result.update(metadata)
    render_summary(ledger, result)
    return {"unverified": 2, "fail": 1, "pass": 0}[status], result


def rule_inventory(findings, resolved, applicability):
    grouped = {}
    for item in [*findings, *resolved]:
        grouped.setdefault(item["rule_id"], []).append(item)
    result = []
    precedence = {
        "conflict": 0,
        "unverified": 1,
        "fail": 2,
        "out-of-scope": 3,
        "pass": 4,
    }
    for number in range(1, 36):
        rule = f"REQ-{number:02}"
        entries = grouped.get(rule, [])
        status = "pass" if applicability.get(rule, True) else "out-of-scope"
        if entries:
            status = min((item["status"] for item in entries), key=precedence.get)
        result.append(
            {
                "rule_id": rule,
                "status": status,
                "finding_count": len(entries),
                "agent_attested": sum(
                    item.get("evidence_kind") == "agent-attested" for item in entries
                ),
            }
        )
    return result


def overall_status(findings):
    priority = {"conflict": 0, "unverified": 1, "fail": 2, "pass": 3, "out-of-scope": 4}
    worst = min({item["status"] for item in findings} | {"pass"}, key=priority.get)
    return {"conflict": "unverified", "out-of-scope": "pass"}.get(worst, worst)


def original_contract(events):
    snapshot = latest(events[::-1], "snapshot")
    proof = latest(events[::-1], "assessment")
    require(snapshot["id"] == proof["snapshot_id"], "Original assessment/snapshot mismatch")
    require(snapshot["id"] == digest(snapshot["value"]), "Original snapshot identity mismatch")
    return {
        "snapshot_id": snapshot["id"],
        "snapshot": snapshot["value"],
        "assertions": proof["stats"]["assertions"],
        "debug_records": proof["stats"]["debug_records"],
    }
