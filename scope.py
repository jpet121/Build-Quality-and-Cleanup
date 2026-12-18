import importlib.metadata
import os
from pathlib import Path
from operator import itemgetter
import stat
import subprocess
from functools import partial

from common import checked_record, POLICY, checked_path, content_sequence, digest, has_path_link, inside, issue, keys, matches, nonempty_string, path_role, records, require, typed

PLAN_FIELDS = {'version', 'maintained', 'protected', 'entrypoints', 'configurations',
               'document_globs', 'embedded_prose', 'pointer_forms', 'readable_external'}


def validate_strings(value, label):
    typed(value, list, label)
    for item in value:
        require(nonempty_string(item), f"Invalid {label} entry")
    require(len(value) == len(set(value)), f"Duplicate {label} entries")


def validate_configurations(plan, root):
    identifiers = []
    for config in records(plan["configurations"], id=nonempty_string, facts=dict, tests=list):
        identifiers.append(config["id"])
        keys(
            config["facts"],
            (),
            ("python_version", "rust_edition", "features", "target", "platform"),
        )
        for name, value in config["facts"].items():
            typed(value, list if name == "features" else str, f"Configuration {name}")
        if "features" in config["facts"]:
            validate_strings(config["facts"]["features"], "features")
        test_ids = []
        for test in records(config["tests"], id=nonempty_string, argv=list, cwd=str):
            require(bool(test["argv"]), "Empty test command")
            require(nonempty_string(test["argv"][0]), "Empty test executable")
            require(
                all(type(argument) is str for argument in test["argv"]),
                "Test arguments must be strings",
            )
            checked_path(root, test["cwd"])
            test_ids.append(test["id"])
        require(len(test_ids) == len(set(test_ids)), "Duplicate test IDs")
    require(len(identifiers) == len(set(identifiers)), "Duplicate configuration IDs")
    return set(identifiers)


def validate_plan(plan, root):
    keys(plan, PLAN_FIELDS)
    require(typed(plan["version"], int, "version") == 1, "Unsupported plan version")
    for name in ("maintained", "document_globs", "pointer_forms"):
        validate_strings(plan[name], name)
    require(bool(plan["maintained"]), "Declare maintained scope")
    require(
        set(plan["pointer_forms"]) <= {"markdown-reference", "file-hardlink"},
        "Unsupported declared pointer form",
    )
    configs = validate_configurations(plan, root)
    typed(plan["entrypoints"], list, "entrypoints")
    for entry in plan["entrypoints"]:
        checked_record(entry, path=str, kind={"executable", "library", "test", "resource"}, configs=list)
        checked_path(root, entry["path"])
        validate_strings(entry["configs"], "entrypoint configs")
        require(set(entry["configs"]) <= configs, "Unknown entrypoint configuration")
    for item in records(plan["protected"], path=str, kind={"external", "history"}, provenance=nonempty_string):
        checked_path(root, item["path"])
    for item in records(plan["readable_external"], path=str, provenance=nonempty_string):
        require(Path(item["path"]).is_absolute(), "Invalid readable target")
    for item in records(plan["embedded_prose"], path=str, start_line=int, end_line=int, role={"prompt", "documentation"}):
        checked_path(root, item["path"])
        require(0 < item["start_line"] <= item["end_line"], "Invalid prose span")
        require(
            path_role(item["path"], plan) == "maintained",
            "Embedded prose contradicts protected scope",
        )
    return plan


def vcs_state(root):
    git = ['git', '--no-optional-locks', '-c', 'core.fsmonitor=false', '-C', str(root)]
    run = partial(subprocess.run, capture_output=True, check=False)
    try:
        head = run(git + ["rev-parse", "HEAD"])
        index = run(git + ["ls-files", "--stage", "-z"])
        untracked = run(git + ['ls-files', '--others', '--exclude-standard', '-z'])
        ignored = run(git + ['ls-files', '--others', '--ignored', '--exclude-standard', '-z'])
        require(index.returncode == 0, "No supported Git index")
        require(untracked.returncode == 0 and ignored.returncode == 0, 'No supported Git working-state evidence')
        entries = []
        for value in index.stdout.decode("utf-8").split("\0"):
            if value:
                metadata, path = value.split("\t", 1)
                mode, blob, stage = metadata.split()
                entries.append({"path": path, "mode": mode, "blob": blob, "stage": int(stage)})
        return {
            "available": True,
            "head": head.stdout.decode().strip(),
            "index_sha256": digest(index.stdout),
            "tracked": sorted(entry["path"] for entry in entries),
            "entries": entries,
            'untracked': untracked.stdout.decode('utf-8').split('\0'),
            'ignored': ignored.stdout.decode('utf-8').split('\0'),
        }
    except (OSError, ValueError):
        return {"available": False, "head": "", "index_sha256": "", "tracked": [], "entries": []}


def file_record(path, root, role):
    before = path.stat()
    require(stat.S_ISREG(before.st_mode), "Source must be a readable regular file")
    raw = path.read_bytes()
    after = path.stat()
    attributes = (
        "st_dev",
        "st_ino",
        "st_size",
        "st_mtime_ns",
        "st_ctime_ns",
        "st_nlink",
    )
    identity = tuple(getattr(before, name) for name in attributes)
    current = tuple(getattr(after, name) for name in attributes)
    require(identity == current, "Source changed during capture")
    require(len(raw) == after.st_size, "Source size changed during capture")
    sequence, text = content_sequence(raw)
    return {
        "path": path.relative_to(root).as_posix(),
        "sha256": digest(raw),
        "size": len(raw),
        "role": role,
        "object_id": f"{after.st_dev}:{after.st_ino}",
        "links": after.st_nlink,
        "representation": "text-lines" if text else "raw-bytes",
        "text_lines": len(sequence) if text else None,
    }


def inventory(root, plan):
    records = []
    paths, findings = walk_sources(root)
    for path in paths:
        relative = path.relative_to(root).as_posix()
        role = path_role(relative, plan)
        if role == 'maintained' and not matches(relative, plan['maintained']):
            findings.append(issue('REQ-27', relative, 'unclassified', 'explicit provenance',
                                  'Maintained file omitted from scope', 'unverified'))
        try:
            records.append(file_record(path, root, role))
        except (OSError, ValueError) as error:
            finding = issue('REQ-31', relative, str(error), 'stable readable source',
                            'Cannot capture source coherently', 'unverified')
            finding.update(request_type='capability', baseline_blocking=True)
            findings.append(finding)
    # An entrypoint may also be protected. Report a missing path once.
    declarations = plan['entrypoints'] + plan['protected']
    for declaration in {row['path']: row for row in declarations}.values():
        path = checked_path(root, declaration['path'])
        if not path.exists():
            finding = issue('REQ-31', declaration['path'], 'declared path missing',
                            'existing classified source identity', 'Declared scope path does not exist', 'unverified')
            finding.update(request_type='capability', baseline_blocking=True)
            findings.append(finding)
    return sorted(records, key=itemgetter('path')), findings


def walk_sources(root):
    paths = []
    findings = []
    errors = []
    for current, directories, names in os.walk(root, onerror=errors.append, followlinks=False):
        here = Path(current)
        if here == root:
            directories[:] = sorted(set(directories) - {".git"})
            names = list(set(names) - {".git"})
        for name in sorted(directories):
            path = here / name
            if has_path_link(path):
                directories.remove(name)
                findings.append(issue("REQ-27", path.relative_to(root).as_posix(), "directory link",
                                      "bounded supported scope", "Unsupported directory link", "unverified",
                                      request_type="capability", baseline_blocking=True))
        for name in sorted(names):
            path = here / name
            if path.is_symlink():
                findings.append(
                    issue(
                        "REQ-14",
                        path.relative_to(root).as_posix(),
                        "file symlink",
                        "supported pointer",
                        "Unsupported file symlink",
                        "unverified", request_type="capability", baseline_blocking=True,
                    )
                )
            else:
                paths.append(path)
    if errors:
        raise errors[0]
    return paths, findings


def capture(root, mode, plan):
    root = Path(root).resolve()
    require(root.is_dir(), 'Project directory does not exist')
    records, findings = inventory(root, plan)
    versions = {'python': os.sys.version.split()[0]}
    if mode != 'python':
        for name in ('tree-sitter', 'tree-sitter-rust'):
            try:
                versions[name] = importlib.metadata.version(name)
            except importlib.metadata.PackageNotFoundError:
                versions[name] = 'unavailable'
    engine = Path(__file__).parent
    sources = sorted(engine.glob('*.py')) + sorted(engine.glob('*.md'))
    versions['engine_sha256'] = digest({p.name: digest(p.read_bytes()) for p in sources})
    external = []
    for item in plan['readable_external']:
        original = Path(item['path'])
        require(not has_path_link(original), 'Readable external links are unsupported')
        path = original.resolve()
        require(not inside(path, root), 'Readable external path must be outside project')
        require(path.is_file() and not path.is_symlink(), 'Declare a readable regular external file')
        info = path.stat()
        external.append({'path': str(path), 'sha256': digest(path.read_bytes()),
                         'object_id': f'{info.st_dev}:{info.st_ino}', 'links': info.st_nlink})
    snapshot = {'root': str(root), 'mode': mode, 'files': records, 'external': external,
                'configuration': plan, 'policy': POLICY, 'parsers': versions,
                'vcs': vcs_state(root)}
    return snapshot, digest(snapshot), findings
