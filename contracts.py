from collections import Counter
from pathlib import Path
import re

from common import content_group, require, assertion_record, digest, issue, read_source, strict_json


def assertion_inventory(snapshot, code_assertions):
    inventory, occurrences = [], Counter()
    for assertion in code_assertions:
        path = assertion["path"]
        symbol = assertion["locator"].rsplit(":", 1)[0]
        identity = {"path": path, "symbol": symbol, "meaning": assertion["meaning"]}
        key = digest(identity)
        identity["occurrence"] = occurrences[key]
        occurrences[key] += 1
        inventory.append({**assertion, "id": digest(identity), "kind": "test"})
    for record in snapshot["files"]:
        if (record["role"], Path(record["path"]).name.casefold()) != ("maintained", "requirements.md"):
            continue
        source = read_source(snapshot, record["path"]).decode("utf-8")
        for number, line in enumerate(source.splitlines(), 1):
            text = " ".join(line.split())
            if not text or text.startswith("#") or re.fullmatch(r"[|:\s-]+", text):
                continue
            key = digest({"path": record["path"], "text": text})
            identity = {"path": record["path"], "meaning": key, "occurrence": occurrences[key]}
            occurrences[key] += 1
            inventory.append({
                **assertion_record(record["path"], "line", number, text, meaning=key),
                "id": digest(identity), "kind": "requirement",
            })
    return inventory


def contract_reviews(snapshot, assertions):
    duties = []
    grouped = {}
    for assertion in assertions:
        grouped.setdefault(assertion['path'], []).append(assertion)
    paths = sorted(r['path'] for r in snapshot['files'] if r['role'] == 'maintained')
    for path in paths:
        duties.append(issue(
            'REQ-34', path, 'behavior/meaning review missing',
            'preserved required behavior and meaning',
            'Review this file against its original contract', 'unverified',
        ))
        if path not in grouped:
            continue
        items = grouped[path]
        rule = {'requirement': 'REQ-11', 'test': 'REQ-33' if path.lower().endswith('.rs') else 'REQ-10'}[items[0]['kind']]
        duties.append(issue(
            rule,
            path,
            {'assertions': [{'id': a['id'], 'locator': a['locator']} for a in items]},
            'all original assertion meanings and actual execution coverage',
            'Review every listed assertion in its source context',
            'unverified',
        ))
    return duties


def preserved_contracts(snapshot, stats, baseline):
    findings = []
    current = {item["id"] for item in stats["assertions"]}
    for old in baseline["assertions"]:
        if old["id"] not in current:
            rule = {
                "requirement": "REQ-11",
                "test": "REQ-33" if old["path"].lower().endswith(".rs") else "REQ-10",
            }[old["kind"]]
            findings.append(
                issue(
                    rule,
                    old["path"],
                    old["id"],
                    "original assertion identity",
                    "Assertion removed or changed; preserve original meaning before proceeding",
                    "conflict",
                    old["locator"],
                )
            )
    findings.extend(preserved_sources(snapshot, baseline["snapshot"]))
    findings.extend(preserved_debug(snapshot, stats, baseline))
    for finding in findings:
        finding.update(original_snapshot_id=digest(baseline['snapshot']), candidate_snapshot_id=digest(snapshot))
    return findings


def preserved_sources(snapshot, original):
    records = {}
    for item in snapshot["files"] + snapshot["external"]:
        group = content_group(item["path"], snapshot["configuration"])
        records["path", item["path"]] = item
        records["blob", item["sha256"], group] = item
        records["blob", item["sha256"]] = item
    findings = []
    for old in original["files"] + original["external"]:
        group = content_group(old["path"], original["configuration"])
        same_blob = records.get(("blob", old["sha256"], group), records.get(("blob", old["sha256"]), {}))
        current = records.get(("path", old["path"]), same_blob)
        maintained = old.get("role") == "maintained"
        if maintained and not current:
            continue
        expected = {"role": old.get("role", "readable-external")}
        actual = {"role": current.get("role", "readable-external")}
        if maintained:
            expected["category"] = group
            actual["category"] = content_group(current["path"], snapshot["configuration"])
        else:
            fields = ("sha256", "object_id", "path")
            require(set(fields) <= old.keys(), "Incomplete original source identity")
            expected.update(zip(fields, map(old.get, fields)))
            actual.update(zip(fields, map(current.get, fields)))
            expected["location"] = str(Path(original["root"]) / old["path"])
            actual["location"] = str(Path(snapshot["root"]) / current.get("path", old["path"]))
        if actual != expected:
            findings.append(
                issue(
                    "REQ-27",
                    old["path"],
                    actual,
                    expected,
                    "Source category or protected identity/location changed", status="fail",
                    protected_role=old.get("role", "readable-external"),
                    original_path=old["path"],
                )
            )
    return findings


def debug_streams(snapshot, expected):
    observed, streams, findings = Counter(), {}, []
    for record in snapshot["files"]:
        path = record["path"]
        if record["role"] != "maintained" or not path.lower().endswith(".jsonl"):
            continue
        try:
            values, problems = debug_values(snapshot, path, expected)
            findings.extend(problems)
            for identity, run in values:
                observed[identity] += 1
                streams.setdefault(str(run), set()).add(path)
        except (OSError, UnicodeError, ValueError, AttributeError):
            findings.append(
                issue(
                    "REQ-19",
                    path,
                    "unreadable candidate stream",
                    "complete parseable JSONL",
                    "Debug consolidation cannot be verified",
                    "unverified",
                )
            )
    for run, paths in streams.items():
        if len(paths) > 1:
            findings.append(
                issue(
                    "REQ-19",
                    "@project",
                    sorted(paths),
                    "one JSONL per run",
                    f"Run {run} is fragmented across streams",
                )
            )
    return observed, findings


def debug_values(snapshot, path, expected):
    values = []
    findings = []
    lines = read_source(snapshot, path).decode("utf-8").splitlines()
    for number, line in enumerate(lines, 1):
        value = strict_json(line)
        body = value.get("record", value)
        identity = digest(body)
        if identity not in expected:
            continue
        run = value.get("run_id") or body.get("run_id")
        if run is None or str(run) != str(expected[identity]["run_id"]):
            finding = issue(
                "REQ-19",
                path,
                run,
                expected[identity]["run_id"],
                "Debug run association is unverified",
                "unverified",
                locator=f"line:{number}",
            )
            finding["request_type"] = "capability"
            findings.append(finding)
        values.append((identity, run))
    return values, findings


def preserved_debug(snapshot, stats, baseline):
    originals = baseline.get("debug_records", [])
    if not originals:
        return []
    expected = {item["digest"]: item for item in originals}
    observed, findings = debug_streams(snapshot, expected)
    observed.update(item["digest"] for item in stats["debug_records"])
    counts = Counter(item['digest'] for item in originals)
    missing = counts - observed
    for identity, count in (observed - counts).items():
        finding = issue('REQ-19', expected[identity]['path'], {'digest': identity, 'extra_records': count},
                        'preserved original event multiplicity', 'Original event identity has ambiguous extra copies', 'unverified')
        finding['request_type'] = 'capability'
        findings.append(finding)
    for identity, count in missing.items():
        original = expected[identity]
        findings.append(
            issue(
                "REQ-19",
                original["path"],
                {"digest": identity, "missing_records": count},
                "all original record values/identity/provenance",
                "Original debug data changed or disappeared",
            )
        )
    return findings


GROUPS = ("implementation", "tests", "docs", "other")


def measure_groups(snapshot):
    groups = {name: {"files": 0, "bytes": 0, "lines": 0} for name in GROUPS}
    for record in snapshot["files"]:
        if record["role"] != "maintained":
            continue
        group = groups[content_group(record["path"], snapshot["configuration"])]
        group["files"] += 1
        group["bytes"] += record["size"]
        group["lines"] += record["text_lines"] or 0
    return {
        "groups": groups,
        "bytes": sum(group["bytes"] for group in groups.values()),
    }


def compare_snapshots(original, candidate):
    before = measure_groups(original)
    after = measure_groups(candidate)
    checks = []
    for name in ("implementation", "docs"):
        old, new = before["groups"][name], after["groups"][name]
        checks.append(new["bytes"] < old["bytes"] if old["files"] else new["bytes"] == 0)
    present = any((before["groups"]["implementation"]["files"], before["groups"]["docs"]["files"]))
    reduced = all((*checks, present, after["bytes"] < before["bytes"]))
    status = "eligible" if reduced else "not_reduced"
    if before["groups"] == after["groups"]:
        status = "unchanged"
    return {
        "status": status,
        "baseline": before,
        "after": after,
        "net_bytes": after["bytes"] - before["bytes"],
    }
