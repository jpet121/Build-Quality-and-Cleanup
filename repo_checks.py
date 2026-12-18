from collections import defaultdict
from difflib import SequenceMatcher
import fnmatch
import hashlib
from itertools import combinations
from operator import itemgetter
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from common import content_sequence, digest, has_path_link, inside, issue, matches, path_role, read_source, require, strict_json, typed


def exact_content(objects, snapshot):
    findings = []
    duplicates = defaultdict(list)
    for record in objects.values():
        duplicates[record["sha256"]].append(record)
    excess = 0
    for group in duplicates.values():
        group_size = len(group)
        canonical_path = group[0]['path']
        if group_size > 1:
            reference = read_source(snapshot, canonical_path)
            equal = [item for item in group[1:] if read_source(snapshot, item["path"]) == reference]
            require(len(equal) == group_size - 1, 'Hash/content disagreement prevents canonical identity')
            excess += sum(item["size"] for item in equal)
            for record in equal:
                findings.append(
                    issue(
                        "REQ-12",
                        record["path"],
                        canonical_path,
                        "one canonical content object",
                        "Exact duplicate content",
                    )
                )
    return findings, excess


def pair_similarity(first, second, unit):
    """Return the exact qualifying ratio or zero for a rejected pair."""
    if unit == "text_lines":
        first, _ = content_sequence(first)
        second, _ = content_sequence(second)
    shorter, longer = sorted((first, second), key=len)
    length = len(shorter)
    if not length:
        return 0.0
    # An entire matching prefix or suffix reaches the upper bound in both
    # directions. Avoid quadratic matching on repeated lines in appended logs.
    if longer[:length] == shorter or longer[-length:] == shorter:
        return 2.0 * length / (length + len(longer))
    # Disjoint sequences cannot contribute even one matching block.
    # Keep the multiset bound for pairs with some shared content.
    if set(shorter).isdisjoint(longer):
        return 0.0
    forward = SequenceMatcher(None, first, second, autojunk=False)
    # Multiset overlap bounds both directions, even with repeated lines.
    if forward.quick_ratio() <= 0.80:
        return 0.0
    return max(
        forward.ratio(),
        SequenceMatcher(None, second, first, autojunk=False).ratio(),
    )


def near_content(objects, snapshot):
    sources = snapshot["files"] + snapshot["external"]
    records = dict(zip(map(itemgetter("path"), sources), sources))
    findings = []
    for left, right in combinations(objects.values(), 2):
        if left["sha256"] == right["sha256"]:
            continue
        # At most the shorter sequence can match. Mixed pairs compare bytes.
        unit = "size" if None in (left["text_lines"], right["text_lines"]) else "text_lines"
        x, y = left[unit], right[unit]
        if 5 * min(x, y) <= 2 * (x + y):
            continue
        first = read_source(snapshot, left["path"], records)
        second = read_source(snapshot, right["path"], records)
        ratio = pair_similarity(first, second, unit)
        if ratio > 0.80:
            findings.append(
                issue(
                    "REQ-13",
                    right["path"],
                    ratio,
                    0.80,
                    f'Near-duplicate of {left["path"]}',
                    locator=left["path"],
                )
            )
    return findings


def pointer_findings(snapshot):
    findings = []
    if max(map(itemgetter('links'), snapshot['files']), default=0) < 2:
        return findings
    alias_paths = defaultdict(dict)
    for record in snapshot['files'] + snapshot['external']:
        alias_paths[record['object_id']][Path(record['path'])] = record['path']
    for record in snapshot['files']:
        if record['role'] != 'maintained':
            continue
        if record['links'] > 1:
            known_paths = list(alias_paths[record['object_id']].values())
            known = len(known_paths)
            if 'file-hardlink' not in snapshot['configuration']['pointer_forms']:
                finding = issue('REQ-14', record['path'], 'hardlink', 'selected pointer support',
                                'Hardlink form not selected', 'unverified')
                finding['request_type'] = 'capability'
                findings.append(finding)
            if record['links'] > known:
                finding = issue('REQ-14', record['path'], {'native': record['links'], 'known': known},
                                'every alias classified', 'Unknown hardlink aliases', 'unverified')
                finding['request_type'] = 'capability'
                findings.append(finding)
            finding = issue('REQ-14', record['path'], 'consumer evidence missing', 'current consumer/alias verification',
                            'Verify pointer consumers and protected aliases', 'unverified')
            finding['known_alias_paths'] = known_paths
            findings.append(finding)
    return findings


def resolve_reference(snapshot, path, reference):
    root = Path(snapshot['root'])
    url = urlsplit(reference.strip('<>'))
    if url.scheme in {'http', 'https', 'mailto', 'tel'}:
        return None, []
    if not url.path:
        return None, []
    source_path = reference.strip('<>').partition('#')[0].partition('?')[0]
    destination = (root / path).parent / unquote(source_path)
    findings = []
    if 'markdown-reference' not in snapshot['configuration']['pointer_forms']:
        findings.append(issue('REQ-14', path, reference, 'selected pointer form',
                        'Markdown reference form not selected', 'unverified', request_type='capability'))
    if has_path_link(destination):
        finding = issue('REQ-14', path, reference, 'supported direct path',
                        'Reference traverses an unsupported link', 'unverified')
        finding['request_type'] = 'capability'
        return None, findings + [finding]
    if not destination.exists():
        return None, findings + [issue('REQ-14', path, reference, 'resolvable reference', 'Broken path reference')]
    destination = destination.resolve()
    if inside(destination, root):
        return destination.relative_to(root).as_posix(), findings
    declared = set(map(itemgetter('path'), snapshot['external']))
    if str(destination) not in declared:
        findings.append(issue('REQ-14', path, reference, 'declared readable file',
                              'Reference escapes readable scope', 'unverified'))
    else:
        read_source(snapshot, str(destination))
    return None, findings


def reference_edges(snapshot):
    known = {item["path"]: item for item in snapshot["files"]}
    records = known.copy()
    external = snapshot["external"]
    records.update(zip(map(itemgetter("path"), external), external))
    edges, findings = defaultdict(set), []
    for path, record in known.items():
        if record["role"] != "maintained":
            continue
        document = Path(path).suffix.lower() in {".md", ".txt"}
        document |= matches(path, snapshot["configuration"]["document_globs"])
        if not document:
            continue
        try:
            text = read_source(snapshot, path, records).decode("utf-8")
        except UnicodeError:
            continue
        references = re.finditer(r"\[[^\]]*\]\(([^)]+)\)", text)
        cursor, line = 0, 1
        for index, match in enumerate(references, 1):
            reference = match.group(1)
            target, problems = resolve_reference(snapshot, path, reference)
            findings.extend(problems)
            if target is not None:
                edges[path].add(target)
                line += text.count('\n', cursor, match.start())
                cursor = match.start()
                findings.append(issue(
                    'REQ-14', path, {'reference': reference, 'target': target, 'locator': f'line:{line}:link:{index}'},
                    'verified current pointer consumer', 'Review this link and its retained content',
                    'unverified', locator='file',
                ))
    return edges, findings


def reference_graph(snapshot):
    known = {item["path"]: item for item in snapshot["files"]}
    edges, findings = reference_edges(snapshot)
    roots = {entry["path"] for entry in snapshot["configuration"]["entrypoints"]}
    reachable, pending = set(), list(roots)
    while pending:
        current = pending.pop()
        if current not in reachable:
            reachable.add(current)
            pending.extend(edges[current])
    findings.extend(reference_cycles(edges))
    for path, record in known.items():
        if record["role"] == "maintained" and path not in reachable:
            finding = issue(
                    "REQ-16",
                    path,
                    "no proved root path",
                    "real entrypoint/reference evidence",
                    "Resolve orphan status without inventing usefulness",
                    "unverified",
                )
            finding['declared_entrypoints'] = sorted(roots)
            finding['reachable_count'] = len(reachable)
            findings.append(finding)
    return findings


def reference_cycles(edges):
    findings = []
    completed = set()
    for start in list(edges):
        active = set()
        pending = [(start, False)]
        while pending:
            node, leaving = pending.pop()
            if leaving:
                active.discard(node)
                completed.add(node)
                continue
            if node in active:
                findings.append(
                    issue(
                        "REQ-14",
                        node,
                        "reference cycle",
                        "resolved acyclic pointer chain",
                        "Review cyclic path references",
                        "unverified",
                    )
                )
                continue
            if node in completed:
                continue
            active.add(node)
            pending.append((node, True))
            pending.extend((target, False) for target in sorted(edges.get(node, ())))
    return findings


def indexed_exhaust(snapshot):
    findings = []
    records = {item["path"]: item for item in snapshot["files"]}
    if not snapshot["vcs"]["available"]:
        for rule in ("REQ-17", "REQ-18", "REQ-19"):
            findings.append(issue(
                rule,
                "@project",
                "Git index unavailable",
                "verified proposed index",
                "Committed-scope check incomplete",
                "unverified", request_type='capability'))
    rules = {
        "REQ-17": ["**/__pycache__/**", "**/*.pyc"],
        "REQ-18": ["**/*.log"],
        "REQ-19": ["**/DBG-*.json"],
    }
    for path in snapshot["vcs"]["tracked"]:
        if records.get(path, {}).get("role", "maintained") != "maintained":
            continue
        for rule, patterns in rules.items():
            if matches(path.casefold(), patterns):
                findings.append(
                    issue(
                        rule,
                        path,
                        "indexed exhaust",
                        "zero indexed exhaust",
                        "Remove or consolidate tracked artifact",
                    )
                )
    return findings


def exhaust_findings(snapshot):
    findings = indexed_exhaust(snapshot)
    debug_records = []
    for record in snapshot["files"]:
        path = record["path"]
        if record["role"] != "maintained" or not fnmatch.fnmatchcase(Path(path).name.casefold(), "dbg-*.json"):
            continue
        try:
            value = strict_json(read_source(snapshot, path).decode('utf-8'))
            values = value if isinstance(value, list) else [value]
            for position, item in enumerate(values):
                typed(item, dict, 'original debug record')
                require(item.get('run_id') is not None, 'Original debug records need explicit run association')
                debug_records.append({
                    'digest': digest(item),
                    'run_id': item['run_id'],
                    'path': path,
                    'source_index': position,
                    'event_id': item.get('id'),
                })
        except (OSError, UnicodeError, ValueError):
            findings.append(issue(
                "REQ-19",
                path,
                "unreadable debug record",
                "lossless consolidation evidence",
                "Cannot inventory debug values",
                "unverified", request_type='capability', baseline_blocking=True))
    return findings, debug_records


def inspect_repository(snapshot):
    records = [item for item in snapshot['files'] if item['role'] == 'maintained']
    objects = {record['object_id']: record for record in reversed(records)}
    findings, excess = exact_content(objects, snapshot)
    near = near_content(objects, snapshot)
    findings.extend(near)
    stats = {
        'exact_duplicate_bytes': excess,
        'content_objects': len(objects),
        'physical_source_bytes': sum(record['size'] for record in objects.values()),
        'near_duplicate_pairs': len(near),
    }
    findings.extend(pointer_findings(snapshot))
    findings.extend(reference_graph(snapshot))
    findings.extend(index_relationship(snapshot))
    exhaust, debug_records = exhaust_findings(snapshot)
    findings.extend(exhaust)
    for record in records:
        depth = len(Path(record['path']).parts) - 1
        if depth > 3:
            findings.append(issue('REQ-15', record['path'], depth, 3, 'Directory depth exceeds limit'))
    findings.append(issue('REQ-27', '@project', 'scope classification review missing', 'actual provenance/coverage evidence',
                          'Verify maintained, protected, and readable roles', 'unverified'))
    stats.update({'debug_records': debug_records, 'maximum_depth': max([0] + [len(Path(item['path']).parts) - 1 for item in records])})
    return findings, stats


def index_relationship(snapshot):
    findings = []
    records = {item["path"]: item for item in snapshot["files"]}
    sources = records.copy()
    external = snapshot["external"]
    sources.update(zip(map(itemgetter("path"), external), external))
    for entry in snapshot["vcs"].get("entries", []):
        path = entry["path"]
        record = records.get(path)
        if path_role(path, snapshot["configuration"]) != "maintained":
            continue
        if record is None or entry["stage"] != 0:
            findings.append(issue(
                "REQ-30",
                path,
                entry["stage"],
                "coherent index/working candidate",
                "Git index entry is missing or unresolved in the working tree",
                "unverified", request_type='capability'))
            continue
        raw = read_source(snapshot, path, sources)
        algorithm = "sha256" if len(entry["blob"]) == 64 else "sha1"
        blob = hashlib.new(algorithm, b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        if blob != entry["blob"]:
            findings.append(issue(
                "REQ-30",
                path,
                {"index_blob": entry["blob"], "working_blob": blob},
                "exact candidate bytes or verified equivalence",
                "Git index and tested working-tree bytes differ",
                "unverified", request_type='capability'))
    return findings
