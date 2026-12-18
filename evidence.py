from operator import itemgetter
from datetime import datetime
from pathlib import Path
import re

from common import checked_record, identified, issue, keys, nonempty_string, read_source, require
from contracts import preserved_contracts, compare_snapshots, measure_groups
from storage import latest, original_contract

EVIDENCE_STATUSES = set("pass fail unverified conflict".split())

SEMANTIC_RULES = {f"REQ-{n:02}" for n in (1, 2, 3, 4, 8, 9, 10, 11, 14, 16, 19, 22, 23, 24, 25, 27, 33, 34, 35)}
INDEPENDENT_OF_CONFIG = {f"REQ-{n:02}" for n in (11, 14, 16, 19, 22, 23, 24, 25, 27, 34, 35)}
BASELINE_RULES = {'REQ-10', 'REQ-11', 'REQ-33', 'REQ-34'}


def resolve_semantics(snapshot, identifier, findings, events, phase, reuse=False):
    index = evidence_index(events, identifier, phase, reuse)
    unresolved, resolved = [], []
    configurations = [item["id"] for item in snapshot["configuration"]["configurations"]]
    for finding in findings:
        eligible = finding["status"] == "unverified" and finding["rule_id"] in SEMANTIC_RULES
        eligible &= finding.get("request_type", "semantic") == "semantic"
        if not eligible:
            unresolved.append(finding)
            continue
        configs = configurations[:1] if finding["rule_id"] in INDEPENDENT_OF_CONFIG else configurations
        passed, result = semantic_resolution(configs, finding, index, phase, reuse)
        (resolved if passed else unresolved).append(result)
    return unresolved, resolved


def evidence_index(events, identifier, phase, reuse):
    index = {}
    phases = (phase, "baseline") if reuse else (phase,)
    for event in events:
        if event["kind"] != "semantic_evidence":
            continue
        entry = event["payload"]
        if (entry["snapshot_id"] != identifier or entry["phase"] not in phases):
            continue
        artifact = entry["artifact"]
        for rule in entry["rule_ids"]:
            key = (rule, artifact["path"], artifact["locator"])
            index.setdefault(key, {})[entry["configuration_id"]] = entry
    return index


def semantic_resolution(configurations, finding, index, phase, reuse):
    key = finding["rule_id"], finding["path"], finding["locator"]
    by_config = index.get(key, {})
    priority = {"conflict": 0, "fail": 1, "unverified": 2, "pass": 3}
    statuses = set()
    producers = []
    for config in configurations:
        record = by_config.get(config)
        if record is None:
            statuses.add("unverified")
            continue
        statuses.add(record["status"])
        if record["status"] == "pass":
            producers.append(record["producer"]["session_id"])
    status = min(statuses, key=priority.get, default="unverified")
    result = {
        **finding,
        "configuration_ids": configurations,
        "phase": phase,
        "request_type": "semantic",
        "status": status,
    }
    if status == "pass":
        result.update(
            evidence_kind="agent-attested",
            reuse_reason="Exact baseline/candidate snapshot equality" if reuse else None,
            producer_ids=producers,
        )
    return status == "pass", result


def tests_pending(snapshot, identifier, stats, events, phase, reuse=False):
    findings = []
    configs = snapshot["configuration"]["configurations"]
    for config in configs:
        required = {item["id"] for item in stats["assertions"] if item["kind"] == "test"}
        pending, executed = configuration_tests(
            snapshot, identifier, config, required, events, phase, reuse
        )
        findings.extend(pending)
        if not config["tests"] or not required <= executed:
            findings.append(
                issue(
                    "REQ-10",
                    "@project",
                    {"configuration": config["id"], "missing": sorted(required - executed)},
                    "executed protected assertions in each declared configuration",
                    "Test/configuration coverage incomplete", status="unverified",
                    request_type="capability",
                )
            )
    if not configs:
        findings.append(
            issue(
                "REQ-10",
                "@project",
                "no configurations",
                "executed protected assertions",
                "Test/configuration coverage incomplete", status="unverified",
                request_type="capability",
            )
        )
    return findings


def configuration_tests(snapshot, identifier, config, required, events, phase, reuse):
    findings = []
    executed = set()
    for test in config["tests"]:
        criteria = {
            "snapshot_id": (identifier,),
            "configuration_id": (config["id"],),
            "test_id": (test["id"],),
            "phase": (phase, "baseline") if reuse else (phase,),
        }
        value = latest(events, "test_evidence", criteria)
        if value is not None and value["result"]["status"] == "pass":
            executed.update(value["result"]["assertion_ids"])
            continue
        finding = issue(
            "REQ-33" if snapshot["mode"] == "rust" else "REQ-10",
            f'@tests/{config["id"]}/{test["id"]}',
            "execution evidence missing",
            "actual current passing test evidence",
            "Record actual test execution", status="unverified",
            request_type="test",
            configuration_id=config["id"],
            test_id=test["id"],
            phase=phase,
            command=test,
            expected_assertion_ids=sorted(required),
        )

        if value is not None:
            finding["status"] = value["result"]["status"]
        findings.append(finding)
    return findings, executed


def baseline_pending(snapshot, identifier, findings, stats, events, summary=False):
    duties = [item for item in findings if item["rule_id"] in BASELINE_RULES]
    pending, _ = resolve_semantics(snapshot, identifier, duties, events, "baseline")
    inventory = [
        item
        for item in findings
        if item["status"] == "unverified" and (item["rule_id"] == "REQ-31" or item.get("baseline_blocking"))
    ]
    gaps = pending + tests_pending(snapshot, identifier, stats, events, "baseline") + inventory
    if summary:
        return [
            issue(
                "REQ-30",
                "@project",
                len(gaps),
                "complete original baseline evidence",
                "Baseline is not frozen; do not repair yet", status="unverified",
                request_type="capability",
            )
        ]
    return gaps


def evaluate(snapshot, identifier, findings, stats, events, baseline):
    changed = baseline is not None and baseline["snapshot_id"] != identifier
    findings = [item for item in findings if item["rule_id"] != "REQ-35" or changed]
    phase = "candidate" if baseline else "baseline"
    reuse = baseline is not None and baseline["snapshot_id"] == identifier
    pending, resolved = resolve_semantics(snapshot, identifier, findings, events, phase, reuse)
    pending.extend(tests_pending(snapshot, identifier, stats, events, phase, reuse))
    comparison = baseline
    outcome = {
        "status": "awaiting_baseline",
        "reason": "Freeze original tests and contracts before cleanup.",
    }
    if baseline is None:
        stats["size_profile"] = measure_groups(snapshot)
        comparison = original_contract(events)
        pending.extend(baseline_pending(snapshot, identifier, findings, stats, events, summary=True))
    else:
        outcome = compare_snapshots(baseline["snapshot"], snapshot)
        stats["size_profile"] = outcome.pop("after")
        outcome["baseline_snapshot_id"] = baseline["snapshot_id"]
    pending.extend(preserved_contracts(snapshot, stats, comparison))
    stats["cleanup"] = {**outcome, "changed": changed}
    return pending, resolved


def validate_reference(reference, snapshot, identifier, source_field="sha256"):
    keys(reference, ("path", source_field, "locator"))
    require(nonempty_string(reference["locator"]), "Missing source locator")
    records = {item["path"]: item["sha256"] for item in snapshot["files"] + snapshot["external"]}
    records["@project"] = identifier
    path = reference["path"]
    require(path in records, f"Evidence path is outside assessed inventory: {path}")
    require(reference[source_field] == records[path], f"Stale source digest: {path}")
    if source_field == "source_sha256":
        return
    raw = b"" if path == "@project" else read_source(snapshot, path)
    line = re.fullmatch(r"line:(\d+)(?::unit:\d+)?", reference["locator"])
    if line and path != "@project":
        length = len(raw.decode("utf-8").splitlines())
        require(1 <= int(line.group(1)) <= length, "Evidence line does not exist")
    elif path != "@project" and reference["locator"] != "file":
        symbol = re.split(r"::|\.", reference["locator"].removeprefix("module:"))[-1]
        symbol = re.sub(r":\d+$", "", symbol)
        require(
            symbol in raw.decode("utf-8"),
            "Supporting symbol/passage locator does not exist",
        )


def review_keys(snapshot, identifier, findings, baseline):
    phase = 'candidate' if baseline else 'baseline'
    requests, _ = resolve_semantics(snapshot, identifier, findings, [], phase)
    available = {}
    for item in requests:
        if item.get('request_type') == 'semantic':
            key = (item['rule_id'], item['path'], item['locator'])
            available.setdefault(key, set()).update(item['configuration_ids'])
    return available


def validate_semantic(value, snapshot, identifier, available):
    require(value['status'] in {'pass', 'fail', 'unverified', 'conflict'},
            'Invalid semantic status')
    require(nonempty_string(value['rationale']), 'Missing rationale')
    require(len(value['rationale'].split()) >= 3,
            'Provide a specific rationale rather than a generic all-clear')
    generic = ' '.join(re.findall(r'\w+', value['rationale'].lower()))
    require(generic not in {'everything is fine', 'looks good to me', 'all checks pass',
                           'there are no issues', 'it is all clear'},
            'Generic all-clear is insufficient evidence')
    require(bool(value['rule_ids']), 'Missing rule coverage')
    require(len(set(value['rule_ids'])) == len(value['rule_ids']), 'Invalid rule coverage')
    validate_reference(value['artifact'], snapshot, identifier, 'source_sha256')
    require(value['evidence'], 'Provide actual supporting evidence')
    for reference in value['evidence']:
        validate_reference(reference, snapshot, identifier)
    for rule in value['rule_ids']:
        require(rule in SEMANTIC_RULES,
                'This rule requires measurements or capability evidence')
        path = value['artifact']['path']
        locator = value['artifact']['locator']
        key = (rule, path, locator)
        configurations = available.get(key, ())
        require(value['configuration_id'] in configurations,
                f'No semantic duty at this artifact/locator: {rule}')


def validate_test(value, snapshot, stats):
    command = checked_record(value["command"], argv=list, cwd=str, environment=dict)
    result = checked_record(value["result"], status=EVIDENCE_STATUSES, exit_code=None, assertion_ids=list)
    transcript = checked_record(value["transcript"], stdout=str, stderr=str)
    config = identified(snapshot['configuration']['configurations'], value['configuration_id'])
    test = identified(config['tests'], value['test_id'])
    require(command["argv"] == test["argv"], "Test command differs from declared obligation")
    require(
        Path(command["cwd"]).resolve() == (Path(snapshot["root"]) / test["cwd"]).resolve(),
        "Test working tree/cwd differs from assessed candidate",
    )
    require(type(result["exit_code"]) in (int, type(None)), "Invalid exit status")
    require(result['status'] != 'pass' or result['exit_code'] == 0, 'Passing test has nonzero exit status')
    assertions = {item['id']: item for item in stats['assertions'] if item['kind'] == 'test'}
    known = assertions.keys() | {f'test:{config["id"]}:{test["id"]}'}
    require(set(result['assertion_ids']) <= known, 'Unknown assertion execution coverage')
    require(result['status'] != 'pass' or bool(result['assertion_ids']), 'Missing passing assertion execution coverage')
    covered = filter(None, map(assertions.get, result["assertion_ids"]))
    sources = dict(map(itemgetter("path", "sha256"), snapshot["files"]))
    for path in set(map(itemgetter("path"), covered)):
        validate_reference(dict(path=path, sha256=sources[path], locator="file"), snapshot, value["snapshot_id"])
    require(bool("".join(transcript.values()).strip()), "Exit code alone is insufficient evidence")
    environment = command["environment"]
    require(set(map(type, environment.values())) <= {str}, "Environment evidence must contain string facts")
    require(
        {"started_at", "ended_at", "execution_tool"} <= environment.keys(),
        "Missing actual execution provenance/timing",
    )
    started = datetime.fromisoformat(environment["started_at"])
    ended = datetime.fromisoformat(environment["ended_at"])
    require(started.tzinfo is not None, "Start time must include timezone")
    require(ended.tzinfo is not None, "End time must include timezone")
    require(ended >= started, "End precedes start")
    require(nonempty_string(environment["execution_tool"]), "Missing execution tool")
    rust = any(path.lower().endswith(".rs") for path in stats["analyzed_code_paths"])
    runner = environment.get("rustc_version", "") + environment.get("rust_runner", "")
    require(not rust or nonempty_string(runner), "Rust execution requires actual toolchain/runner evidence")


def validate_event(value, snapshot, identifier, available, stats, baseline):
    fields = dict(version=int, kind=str, snapshot_id=str, configuration_id=str, phase=str, producer=dict)
    payloads = {
        "semantic_evidence": dict(rule_ids=list, artifact=dict, status=str, rationale=str, evidence=list),
        "test_evidence": dict(test_id=str, command=dict, result=dict, transcript=dict),
    }
    require(type(value) is dict, "Evidence must be a JSON object")
    require(value.get("kind") in payloads, "Caller event kind is not permitted")
    checked_record(value, **fields, **payloads[value["kind"]])
    require(value["version"] == 1, "Unsupported evidence version")
    require(value["snapshot_id"] == identifier, "Stale snapshot; verify current source before recording")
    identified(snapshot["configuration"]["configurations"], value["configuration_id"])
    require(value["phase"] in {"baseline", "candidate"}, "Invalid evidence phase")
    require(
        value["phase"] != "candidate" or baseline is not None,
        "Freeze the original baseline before candidate evidence",
    )
    require(value["phase"] != "baseline" or baseline is None, "Original baseline is already frozen")
    producer = checked_record(value["producer"], kind=str, session_id=str)
    require(producer['kind'] == 'agent', 'Evidence producer must be identified as agent-supplied')
    require(nonempty_string(producer['session_id']), 'Missing actual producer identity')
    if value["kind"] == "semantic_evidence":
        require("REQ-35" not in value["rule_ids"] or
                (baseline is not None and baseline["snapshot_id"] != identifier),
                "Cleanup review requires a changed frozen baseline")
        validate_semantic(value, snapshot, identifier, available)
    else:
        validate_test(value, snapshot, stats)
    return value
