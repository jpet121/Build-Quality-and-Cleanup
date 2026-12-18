from collections import Counter
from pathlib import Path

from common import issue, limit_findings, matches, read_source
from python_syntax import PythonFacts

def fact_findings(facts):
    findings = []
    path = facts["path"]
    for function in facts["functions"]:
        locator = f"{function['symbol']}:{function['line']}"
        for field, rule, limit in [
            ("length", "REQ-05", 40),
            ("nesting", "REQ-06", 3),
            ("complexity", "REQ-07", 8),
        ]:
            findings.extend(limit_findings(rule, path, function[field], limit,
                                           f'{field} exceeds limit', locator))
        for name in function["unused"]:
            findings.append(
                issue(
                    "REQ-02",
                    path,
                    name,
                    "meaningfully used argument",
                    "Unused slot; preserve required-signature conflicts explicitly",
                    locator=locator,
                )
            )
    findings.extend(code_duties(facts))
    return findings


def code_duties(facts):
    path = facts['path']
    symbols = [
        {'symbol': f['symbol'], 'line': f['line'], 'arguments': f['arguments']}
        for f in facts['functions']
    ]
    checks = {
        'REQ-01': {'module': path, 'callables': symbols},
        'REQ-02': [s for s in symbols if s['arguments']],
        'REQ-03': facts['classes'],
        'REQ-04': symbols,
        'REQ-16': {'module': path},
    }
    findings = []
    for rule, items in checks.items():
        if items:
            findings.append(issue(
                rule, path, items, 'preserved responsibilities and actual consumers',
                'Review this file and every listed responsibility', 'unverified',
            ))
    for function in facts['functions']:
        if function.get('ambiguous_bindings'):
            findings.append(issue(
                'REQ-31', path, function['symbol'], 'unique lexical binding identity',
                'Ambiguous lexical scope', 'unverified', locator=function['symbol'],
                request_type='capability',
            ))
    return findings


def use_inventory(all_facts, modules):
    consumers = {}
    calls = Counter()
    for caller in all_facts:
        imported_values = caller['imports'].values()
        for module, target in modules.items():
            consumers.setdefault(target["path"], set()).update(
                caller["path"]
                for imported in imported_values
                if matches(imported, (module, module + ".*"))
            )
        for call in caller["calls"]:
            first, *remaining = call.split(".")
            alias = caller['imports'].get(first, first)
            resolved = '.'.join([alias, *remaining])
            key = (caller['path'], call)
            calls[key] += 1
            calls.update(
                {
                    (target["path"], resolved[len(module) + 1 :]): 1
                    for module, target in modules.items()
                    if resolved.startswith(module + ".")
                }
            )
    return consumers, calls


def reuse_findings(all_facts, modules):
    findings = []
    consumers, calls = use_inventory(all_facts, modules)
    for facts in all_facts:
        for module in facts["modules"]:
            uses = len(consumers.get(facts["path"], set()))
            if module["length"] < 25 and uses < 3:
                findings.append(
                    issue(
                        "REQ-09",
                        facts["path"],
                        {"lines": module["length"], "uses": uses, "symbol": module["symbol"], "line": module["line"]},
                        "25 lines or 3 resolved consumers",
                        "Short module requires inlining or resolved reuse",
                        "unverified",
                        locator="file",
                    )
                )
        for function in facts["functions"]:
            uses = calls[(facts["path"], function["symbol"])]
            if function["length"] < 25 and uses < 3:
                findings.append(
                    issue(
                        "REQ-08",
                        facts["path"],
                        {"lines": function["length"], "uses": uses, "symbol": function["symbol"], "line": function["line"]},
                        "genuine entrypoint, inlining, or 3 resolved uses",
                        "Confirm helper identity and actual use sites",
                        "unverified",
                        locator="file",
                    )
                )
    return findings


def inspect_code(snapshot):
    mode = snapshot['mode']
    findings, facts = [], []
    selected = {'python': {'.py'}, 'rust': {'.rs'}, 'mixed': {'.py', '.rs'}}[mode]
    other_code = {'.js', '.jsx', '.ts', '.tsx', '.c', '.h', '.cpp', '.hpp', '.go', '.java',
                  '.cs', '.rb', '.sh', '.ps1', '.cmd', '.bat', '.swift', '.kt', '.lua', '.sql'}
    for record in snapshot['files']:
        path = record['path']
        suffix = Path(path).suffix.lower()
        if record['role'] != 'maintained':
            continue
        if suffix in other_code:
            findings.append(issue('REQ-26', path, suffix, mode,
                                  'Maintained code language is outside supported Python/Rust syntax', 'out-of-scope'))
        if suffix not in {'.py', '.rs'}:
            continue
        if suffix not in selected:
            findings.append(issue('REQ-26', path, suffix, mode, 'Code language excluded by selected mode', 'out-of-scope'))
            continue
        item, problems = source_facts(snapshot, path)
        findings.extend(problems)
        if item is not None:
            facts.append(item)
            findings.extend(fact_findings(item))
    modules = {item['path'].removesuffix('.py').replace('/', '.').removesuffix('.__init__'): item for item in facts}
    findings.extend(reuse_findings(facts, modules))
    stats, assertions = code_statistics(facts)
    return findings, stats, assertions


def code_statistics(facts):
    functions = []
    assertions = []
    docs = []
    paths = []
    for item in facts:
        functions.extend(item["functions"])
        assertions.extend(item["assertions"])
        docs.extend(item.get("docs", []))
        paths.append(item["path"])
    maxima = {"length": 0, "complexity": 0, "nesting": 0}
    for function in functions:
        maxima["length"] = max(maxima["length"], function["length"])
        maxima["complexity"] = max(maxima["complexity"], function["complexity"])
        maxima["nesting"] = max(maxima["nesting"], function["nesting"])
    stats = {
        'code_files': len(facts),
        'function_measurements': functions,
        "functions": len(functions),
        "max_function_lines": maxima["length"],
        "max_complexity": maxima["complexity"],
        "max_nesting": maxima["nesting"],
        "embedded_docs": docs,
        "analyzed_code_paths": paths,
    }
    return stats, assertions


def source_facts(snapshot, path):
    findings = []
    try:
        raw = read_source(snapshot, path).decode('utf-8')
        if Path(path).suffix.lower() == '.py':
            item = PythonFacts(raw, path).facts
            findings.extend(issue('REQ-01', path, line, 'reachable statement',
                                  'Statement follows unconditional transfer', locator=f'line:{line}')
                            for line in item['dead_lines'])
        else:
            from rust_checks import rust_facts
            item = rust_facts(raw, path)
            for macro in item['macros']:
                finding = issue(
                    'REQ-31', path,
                    macro['text'], 'verified supported macro expansion',
                    'Expanded macro behavior/metrics are not proved by syntax',
                    'unverified', locator=f'line:{macro["line"]}',
                )
                finding['request_type'] = 'capability'
                findings.append(finding)
        return item, findings
    except (SyntaxError, UnicodeError, OSError, ImportError, ValueError) as error:
        finding = issue('REQ-31', path, str(error), 'complete syntax coverage',
                        'Code analysis incomplete', 'unverified')
        finding['request_type'] = 'capability'
        return None, [finding]
