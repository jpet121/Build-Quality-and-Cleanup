import fnmatch
import hashlib
import json
import math
import os
from pathlib import Path

POLICY = {
    "revision": "build-quality-3",
    "function_lines": 40,
    "nesting": 3,
    "complexity": 8,
    "inline_below": 25,
    "minimum_reuse": 3,
    "similarity": 0.80,
    "directory_depth": 3,
    "document_lines": 120,
    "sentence_words": 20,
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def nonempty_string(value):
    return type(value) is str and bool(value.strip())


def canonical(value):
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def digest(value):
    raw = value if isinstance(value, bytes) else canonical(value)
    return hashlib.sha256(raw).hexdigest()


def unique_pairs(pairs):
    result = {}
    for name, value in pairs:
        require(name not in result, f"Duplicate JSON key: {name}")
        result[name] = value
    return result


def strict_json(text):
    value = json.loads(text, object_pairs_hook=unique_pairs)
    canonical(value)
    return value


def keys(value, required, optional=()):
    require(type(value) is dict, "Expected a JSON object")
    require(set(required) <= value.keys(), f"Missing fields: {set(required) - value.keys()}")
    require(
        value.keys() <= set(required) | set(optional),
        f"Unknown fields: {value.keys() - set(required) - set(optional)}",
    )


def typed(value, expected, label):
    require(type(value) is expected, f"{label} must be {expected.__name__}")
    return value


def records(value, **schema):
    typed(value, list, "record collection")
    for item in value:
        checked_record(item, **schema)
    return value


def identified(items, identifier):
    found = [item for item in items if item["id"] == identifier]
    require(len(found) == 1, f"Unknown or ambiguous identifier: {identifier}")
    return found[0]


def content_sequence(raw):
    try:
        text = raw.decode("utf-8")
        if "\0" not in text:
            return text.splitlines(), True
    except UnicodeError:
        pass
    return raw, False


def matches(path, patterns):
    path = os.path.normcase(path)
    patterns = tuple(map(os.path.normcase, patterns))
    return any(
        fnmatch.fnmatchcase(path, pattern)
        or (pattern.startswith(os.path.normcase("**/")) and fnmatch.fnmatchcase(path, pattern[3:]))
        for pattern in patterns
    )


def path_role(path, plan):
    path = os.path.normcase(path)
    for entry in plan["protected"]:
        prefix = os.path.normcase(entry['path']).rstrip('/\\')
        if path == prefix or path.startswith(prefix + os.sep):
            return entry["kind"]
    return "maintained"


def inside(path, root):
    return Path(path).resolve().is_relative_to(Path(root).resolve())


def has_path_link(path):
    path = Path(path).absolute()
    return any(part.is_symlink() or part.is_junction() for part in (path, *path.parents))


def checked_path(root, relative):
    require(type(relative) is str and relative, "Expected a nonempty relative path")
    path = Path(root) / relative
    require(
        not Path(relative).is_absolute() and inside(path, root), f"Path escapes project: {relative}"
    )
    return path


def read_source(snapshot, relative, records=None):
    if records is None:
        records = {item["path"]: item for item in snapshot["files"] + snapshot["external"]}
    require(relative in records, f"Uncaptured source: {relative}")
    path = Path(relative)
    if not path.is_absolute():
        path = Path(snapshot["root"]) / path
    raw = path.read_bytes()
    require(
        digest(raw) == records[relative]["sha256"], f"Source changed during analysis: {relative}"
    )
    return raw


def issue(rule, path, observed, target, message, status="fail", locator="file", **metadata):
    identity = {
        "rule": rule,
        "path": path,
        "locator": locator,
        "message": message,
        "observed": observed,
    }
    return {
        "rule_id": rule,
        "finding_id": digest(identity)[:20],
        "path": path,
        "locator": locator,
        "observed": observed,
        "target": target,
        "message": message,
        "status": status,
        "evidence_kind": "agent-required" if status == "unverified" else "machine",
        **metadata,
    }


def limit_findings(rule, path, observed, target, message, locator='file'):
    require(type(observed) in (int, float), 'Measurement must be numeric')
    require(math.isfinite(observed), 'Measurement must be finite')
    if observed <= target:
        return []
    return [issue(rule, path, observed, target, message, locator=locator)]


def checked_record(value, **schema):
    keys(value, schema)
    for name, expected in schema.items():
        if isinstance(expected, type):
            typed(value[name], expected, name)
        elif isinstance(expected, set):
            require(value[name] in expected, f"Invalid {name}")
        elif expected is not None:
            require(expected(value[name]), f"Invalid {name}")
    return value


def assertion_record(path, symbol, line, expression, meaning=None):
    return {
        "path": path,
        "locator": f"{symbol}:{line}",
        "meaning": meaning or digest(expression),
        "expression": expression.decode("utf-8") if isinstance(expression, bytes) else expression,
    }


def content_group(path, plan):
    if path_role(path, plan) != "maintained":
        return "protected"
    if Path(path).suffix.lower() in {".py", ".rs"}:
        roots = {
            entry["kind"] for entry in plan["entrypoints"] if os.path.normcase(entry["path"]) == os.path.normcase(path)
        }
        return "tests" if roots == {"test"} else "implementation"
    document = Path(path).suffix.lower() in {".md", ".txt"} or matches(path, plan["document_globs"])
    return "docs" if document else "other"
