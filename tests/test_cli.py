import json
import hashlib
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


CLI = Path(__file__).resolve().parents[1] / 'audit.py'


def evidence_event(snapshot_id, configuration_id, phase, session_id, kind, **payload):
    return {
        'version': 1, 'kind': kind, 'snapshot_id': snapshot_id,
        'configuration_id': configuration_id, 'phase': phase,
        'producer': {'kind': 'agent', 'session_id': session_id},
        **payload,
    }


class CommandContract(unittest.TestCase):
    def test_concurrent_project_fixtures_are_independent(self):
        left = ProjectFlow()
        right = ProjectFlow()
        left.setUp()
        try:
            right.setUp()
            try:
                left.source.write_bytes(b'changed')
                self.assertNotEqual(left.base, right.base)
                self.assertNotEqual(left.source.read_bytes(), right.source.read_bytes())
            finally:
                right.tearDown()
            self.assertFalse(right.base.exists())
            self.assertTrue(left.source.exists())
        finally:
            left.tearDown()
        self.assertFalse(left.base.exists())

    def test_cleanup_rejects_a_changed_scratch_boundary(self):
        fixture = ProjectFlow()
        with tempfile.TemporaryDirectory() as root:
            with patch.dict(os.environ, AUDIT_TEST_ROOT=root):
                fixture.setUp()
                try:
                    with patch.dict(os.environ, AUDIT_TEST_ROOT=str(fixture.project)), self.assertRaises(AssertionError):
                        fixture.tearDown()
                    self.assertTrue(fixture.source.exists())
                finally:
                    fixture.tearDown()
                self.assertFalse(fixture.base.exists())

    def test_unknown_command_returns_structured_invalid_invocation(self):
        completed = subprocess.run(
            [sys.executable, '-B', str(CLI), 'unknown'],
            capture_output=True, text=True, encoding='utf-8', check=False,
        )
        self.assertEqual(completed.returncode, 3)
        self.assertIn('error', json.loads(completed.stdout))

    def test_missing_required_arguments_and_unknown_flags_are_structured_invalid_input(self):
        for arguments in ([], ['audit'], ['verify'], ['--unexpected']):
            with self.subTest(arguments=arguments):
                completed = subprocess.run([sys.executable, '-B', str(CLI), *arguments],
                                           capture_output=True, text=True, encoding='utf-8', check=False)
                self.assertEqual(completed.returncode, 3)
                self.assertIn('error', json.loads(completed.stdout))


class ProjectFlow(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory(dir=os.environ.get('AUDIT_TEST_ROOT'))
        self.base = Path(self.scratch.name)
        self.project = self.base / 'project'
        self.project.mkdir()
        self.source = self.project / 'main.py'
        self.source.write_text('print("hello")\n', encoding='utf-8')
        self.plan = {
            'version': 1, 'maintained': ['**/*'], 'protected': [],
            'entrypoints': [{'path': 'main.py', 'kind': 'executable', 'configs': ['default']}],
            'configurations': [{'id': 'default', 'facts': {}, 'tests': [
                {'id': 'unit', 'argv': [sys.executable, '-B', '-m', 'unittest'], 'cwd': '.'},
            ]}],
            'document_globs': ['**/*.md', '**/*.txt'], 'embedded_prose': [],
            'pointer_forms': ['markdown-reference', 'file-hardlink'], 'readable_external': [],
        }
        self.plan_path = self.base / 'scope.json'
        self.save_plan()
        self.runs = self.base / 'runs'

    def tearDown(self):
        allowed = Path(os.environ.get('AUDIT_TEST_ROOT', tempfile.gettempdir())).resolve()
        self.assertTrue(self.base.resolve().is_relative_to(allowed))
        self.scratch.cleanup()

    def invoke(self, *arguments, event=None):
        completed = subprocess.run(
            [sys.executable, '-B', str(CLI), *map(str, arguments)],
            input=None if event is None else json.dumps(event),
            capture_output=True, text=True, encoding='utf-8', check=False,
        )
        self.assertTrue(completed.stdout.strip(), completed.stderr)
        return completed.returncode, json.loads(completed.stdout)

    def audit(self, mode='python'):
        return self.invoke('audit', '--project', self.project, '--mode', mode,
                           '--scope', self.plan_path, '--runs-dir', self.runs)

    def test_review_is_bound_to_one_helper(self):
        self.source.write_text('def alpha(): return 1\ndef beta(): return 2\n', encoding='utf-8')
        _, result = self.audit()
        requests = [r for r in result['findings'] if r['rule_id'] == 'REQ-08']
        self.assertEqual(len(requests), 2)
        self.assertNotEqual(requests[0]['locator'], requests[1]['locator'])
        sha = hashlib.sha256(self.source.read_bytes()).hexdigest()
        event = evidence_event(result['snapshot_id'], 'default', 'baseline', 'helper-fixture',
                               'semantic_evidence', rule_ids=['REQ-08'], status='pass',
                               artifact=dict(path='main.py', source_sha256=sha, locator='file'),
                               rationale='Exercise single-helper testimony routing in this fixture.',
                               evidence=[dict(path='main.py', sha256=sha, locator='line:1')])
        args = ('record', '--run', result['ledger'])
        self.assertEqual(self.invoke(*args, event=event)[0], 3)
        event['artifact']['locator'] = requests[0]['locator']
        code, answer = self.invoke(*args, event=event)
        self.assertEqual(code, 2)
        remaining = [r['locator'] for r in answer['findings'] if r['rule_id'] == 'REQ-08']
        self.assertEqual(remaining, [requests[1]['locator']])

    def test_audit_preserves_source_and_creates_nonpassing_baseline(self):
        original = self.source.read_bytes()
        code, result = self.audit()
        self.assertEqual(code, 2)
        self.assertEqual(result['status'], 'unverified')
        self.assertTrue(Path(result['ledger']).is_file())
        self.assertEqual(len(result['snapshot_id']), 64)
        self.assertEqual(self.source.read_bytes(), original)

    def test_reports_41_line_function_without_mistaking_40_for_failure(self):
        source = 'def calculate(value):\n' + '    value += 1\n' * 39 + '    return value\n'
        self.source.write_text(source, encoding='utf-8')
        _, result = self.audit()
        violations = [item for item in result['findings'] if item['rule_id'] == 'REQ-05']
        self.assertEqual([item['observed'] for item in violations], [41])
        self.assertEqual(violations[0]['status'], 'fail')
        self.source.write_text(source.replace('    value += 1\n', '', 1), encoding='utf-8')
        _, result = self.audit()
        self.assertFalse([item for item in result['findings'] if item['rule_id'] == 'REQ-05'])
        trailing = source.replace('    value += 1\n', '', 1) + '    # Preserve required context.\n'
        self.source.write_text(trailing, encoding='utf-8')
        _, result = self.audit()
        self.assertEqual([item['observed'] for item in result['findings'] if item['rule_id'] == 'REQ-05'], [41])

    def test_wrapped_prose_and_table_cells_do_not_hide_21_words(self):
        sentence = ('Inspect the selected project and report each confirmed violation before '
                    'requesting targeted repairs from the authorized coding agent for review today.')
        document = self.project / 'README.md'
        document.write_text(sentence.replace('before ', 'before\n') + '\n\n| Task |\n| --- |\n| '
                            + sentence + ' |\n', encoding='utf-8')
        _, result = self.audit()
        violations = [item for item in result['findings'] if item['rule_id'] == 'REQ-21']
        self.assertEqual([item['observed'] for item in violations], [21, 21])

    def test_similarity_strictly_above_80_percent_and_native_alias_identity(self):
        first = self.project / 'first.txt'
        second = self.project / 'second.txt'
        first.write_text('\n'.join(map(str, range(1, 11))) + '\n', encoding='utf-8')
        second.write_text('\n'.join(map(str, range(1, 9))) + '\nx\ny\n', encoding='utf-8')
        _, result = self.audit()
        self.assertFalse([item for item in result['findings'] if item['rule_id'] == 'REQ-13'])
        second.write_text('\n'.join(map(str, range(1, 10))) + '\nx\n', encoding='utf-8')
        _, result = self.audit()
        similar = [item for item in result['findings'] if item['rule_id'] == 'REQ-13']
        self.assertEqual([item['observed'] for item in similar], [0.9])
        second.unlink()
        second.hardlink_to(first)
        _, result = self.audit()
        self.assertFalse([item for item in result['findings'] if item['rule_id'] == 'REQ-12'])

    def test_specific_evidence_is_accepted_but_stale_or_forged_authority_is_rejected(self):
        _, initial = self.audit()
        source_hash = hashlib.sha256(self.source.read_bytes()).hexdigest()
        event = evidence_event(
            initial['snapshot_id'],
            'default',
            'baseline',
            'fixture-agent',
            'semantic_evidence',
            rule_ids=['REQ-34'],
            artifact={'path': 'main.py', 'source_sha256': source_hash, 'locator': 'file'},
            status='pass',
            rationale='Preserve the fixture print behavior.',
            evidence=[{'path': 'main.py', 'sha256': source_hash, 'locator': 'line:1'}],
        )
        code, recorded = self.invoke('record', '--run', initial['ledger'], event=event)
        self.assertEqual(code, 2)
        self.assertEqual(recorded['accepted']['kind'], 'semantic_evidence')
        self.source.write_text('print("changed")\n', encoding='utf-8')
        code, rejected = self.invoke('record', '--run', initial['ledger'], event=event)
        self.assertEqual(code, 3)
        self.assertIn('Stale', rejected['error'])
        event['kind'] = 'completion'
        code, rejected = self.invoke('record', '--run', initial['ledger'], event=event)
        self.assertEqual(code, 3)

    def document_fixture(self):
        self.source.unlink()
        self.document = self.project / 'README.md'
        self.document.write_text('Inspect the selected project.\n', encoding='utf-8')
        self.plan['entrypoints'] = [{'path': 'README.md', 'kind': 'resource', 'configs': ['default']}]
        self.plan['configurations'][0]['tests'][0]['argv'] = [
            sys.executable, '-B', '-c',
            'from pathlib import Path; assert Path("README.md").read_text() == '
            '"Inspect the selected project.\\n"; print("smoke assertion passed")',
        ]
        self.save_plan()
        subprocess.run(['git', '-C', str(self.project), 'init', '-q'], check=True, capture_output=True)
        subprocess.run(['git', '-C', str(self.project), 'config', 'core.autocrlf', 'false'], check=True, capture_output=True)

    def submit_fixture_semantic(self, result, request, *options):
        path = request["path"]
        literals = {'README.md': 'Inspect the selected project.\n',
                    'REQUIREMENTS.md': 'Preserve the inspection instruction.\n',
                    'DBG-one.json': json.dumps({'run_id': 'sample', 'id': 'one', 'value': 7})}
        self.assertIn(path, {'@project', *literals})
        names = {item.name for item in self.project.iterdir()}
        self.assertLessEqual(names, set(literals) | {'.git'})
        for name in names & literals.keys():
            self.assertEqual((self.project / name).read_text(encoding='utf-8'), literals[name])
        sha = (
            result["snapshot_id"]
            if path == "@project"
            else hashlib.sha256((self.project / path).read_bytes()).hexdigest()
        )
        reference = {
            "path": "README.md",
            "sha256": hashlib.sha256(self.document.read_bytes()).hexdigest(),
            "locator": "line:1",
        }
        event = evidence_event(
            result["snapshot_id"],
            request["configuration_ids"][0],
            request["phase"],
            "known-literal-fixture-review",
            "semantic_evidence",
            rule_ids=[request["rule_id"]],
            artifact={"path": path, "source_sha256": sha, "locator": request["locator"]},
            status="pass",
            rationale="Inspect the verified literal fixture contract, preserve its instruction or debug values, and retain the declared consumer.",
            evidence=[reference],
        )
        return self.invoke("record", "--run", result["ledger"], *options, event=event)

    def submit_fixture_test(self, result, request):
        command = self.plan["configurations"][0]["tests"][0]["argv"]
        started = datetime.now(timezone.utc).isoformat()
        completed = subprocess.run(
            command, cwd=self.project, capture_output=True, text=True, check=False
        )
        ended = datetime.now(timezone.utc).isoformat()
        event = evidence_event(
            result["snapshot_id"],
            request["configuration_id"],
            request["phase"],
            "real-subprocess-fixture-runner",
            "test_evidence",
            test_id=request["test_id"],
            command={
                "argv": command,
                "cwd": str(self.project),
                "environment": {
                    "started_at": started,
                    "ended_at": ended,
                    "execution_tool": "unittest subprocess.run",
                },
            },
            result={
                "status": "pass" if completed.returncode == 0 else "fail",
                "exit_code": completed.returncode,
                "assertion_ids": request["expected_assertion_ids"] or ["test:default:unit"],
            },
            transcript={"stdout": completed.stdout, "stderr": completed.stderr},
        )
        return self.invoke("record", "--run", result["ledger"], event=event)

    def finish_document_fixture(self, initial):
        result = initial
        for _ in range(30):
            requests = [item for item in result['evidence_requests'] if item.get('request_type') in {'test', 'semantic'}]
            if not requests:
                break
            request = requests[0]
            if request['request_type'] == 'test':
                code, result = self.submit_fixture_test(result, request)
            else:
                code, result = self.submit_fixture_semantic(result, request)
            self.assertNotEqual(code, 3, result)
        return self.invoke('verify', '--run', result['ledger'])

    def test_normal_commands_complete_only_after_real_current_fixture_evidence(self):
        self.document_fixture()
        _, initial = self.audit()
        code, result = self.finish_document_fixture(initial)
        self.assertEqual(code, 0, result)
        self.assertEqual(result['status'], 'pass')
        self.assertTrue(result['baseline_frozen'])

    def test_recovery_preserves_original_assertions_after_a_repaired_partial_tail(self):
        self.document_fixture()
        requirement = self.project / 'REQUIREMENTS.md'
        requirement.write_text('Preserve the inspection instruction.\n', encoding='utf-8')
        self.plan['entrypoints'].append({'path': 'REQUIREMENTS.md', 'kind': 'resource', 'configs': ['default']})
        self.save_plan()
        _, initial = self.audit()
        code, result = self.finish_document_fixture(initial)
        self.assertEqual(code, 0, result)
        requirement.write_text('', encoding='utf-8')
        ledger = Path(result['ledger'])
        with ledger.open('ab') as stream:
            stream.write(b'{"interrupted":')
        original = ledger.read_bytes()
        code, rejected = self.invoke('verify', '--run', ledger)
        self.assertEqual(code, 3)
        self.assertIn('tail', rejected['error'])
        code, recovered = self.invoke('verify', '--run', ledger, '--recover-to', self.base / 'recovered')
        self.assertEqual(code, 2, recovered)
        self.assertTrue(recovered['baseline_frozen'])
        self.assertEqual(recovered['baseline_snapshot_id'], initial['snapshot_id'])
        self.assertTrue([item for item in recovered['findings'] if item['rule_id'] == 'REQ-11' and item['status'] == 'conflict'])
        self.assertEqual(ledger.read_bytes(), original)

    def test_rust_syntax_counts_inline_modules_closures_and_ignored_argument_slots(self):
        rust = self.project / 'sample.rs'
        rust.write_text(
            '#[cfg(feature="extra")]\nmod helper {\n'
            ' pub fn inspect(_:u8, (value,_):(u8,u8))->u8 {\n'
            '  let choose = |n| if n>0 {n} else {0};\n'
            '  match value {0=>choose(1), x if x>3=>x, _=>0}\n }\n}\n',
            encoding='utf-8',
        )
        _, result = self.audit('rust')
        self.assertEqual(result['stats']['functions'], 2)
        slots = [item for item in result['findings'] if item['rule_id'] == 'REQ-02' and item['status'] == 'fail']
        self.assertEqual([item['observed'] for item in slots], ['_'])
        modules = [item for item in result['findings'] if item['rule_id'] == 'REQ-09']
        self.assertIn(7, [item['observed']['lines'] for item in modules])

    def test_debug_consolidation_cannot_lose_or_change_original_values(self):
        self.document_fixture()
        fragment = self.project / 'DBG-one.json'
        fragment.write_text(json.dumps({'run_id': 'sample', 'id': 'one', 'value': 7}), encoding='utf-8')
        subprocess.run(['git', '-C', str(self.project), 'add', '-A'], check=True, capture_output=True)
        _, initial = self.audit()
        _, baseline = self.finish_document_fixture(initial)
        self.assertTrue(baseline['baseline_frozen'])
        fragment.unlink()
        consolidated = self.project / 'sample.jsonl'
        consolidated.write_text(json.dumps({'run_id': 'sample', 'id': 'one', 'value': 8}) + '\n', encoding='utf-8')
        subprocess.run(['git', '-C', str(self.project), 'add', '-A'], check=True, capture_output=True)
        _, result = self.invoke('verify', '--run', initial['ledger'])
        losses = [item for item in result['findings'] if item['rule_id'] == 'REQ-19' and item['status'] == 'fail']
        self.assertTrue(losses, result)

    def test_literal_prose_profile_handles_unicode_abbreviations_links_and_code(self):
        cases = [
            ('Inspect e.g. two files.', 1, 4),
            ("Inspect a-b and don't retry.", 1, 5),
            ('Inspect café—then retry.', 1, 4),
            ('Inspect version 1.2. Then stop.', 2, 3),
            ('Read [the guide](guide.md).', 1, 3),
            ('Run `python -m pytest`.', 1, 2),
            ('Inspect `a.b` at https://example.test/x.', 1, 4),
            ('Inspect 日本語.', 1, 2),
            ('| Run `a | b`. |', 1, 2),
        ]
        for text, units, maximum in cases:
            with self.subTest(text=text):
                (self.project / 'README.md').write_text(text + '\n', encoding='utf-8')
                _, result = self.audit()
                self.assertEqual(result['stats']['prose_units'], units)
                self.assertEqual(result['stats']['max_sentence_words'], maximum)

    def test_natural_language_in_backticks_does_not_hide_sentence_length(self):
        text = ('`Inspect: the selected project and report each confirmed violation before '
                'requesting targeted repairs from the authorized coding agent for review today.`')
        (self.project / 'README.md').write_text(text, encoding='utf-8')
        _, result = self.audit()
        self.assertEqual(result['stats']['max_sentence_words'], 21)

    def test_verify_rejects_a_ledger_inside_the_inspected_project_without_writing(self):
        _, initial = self.audit()
        copied = self.project / 'run.jsonl'
        copied.write_bytes(Path(initial['ledger']).read_bytes())
        before = {path.name: path.read_bytes() for path in self.project.iterdir()}
        code, rejected = self.invoke('verify', '--run', copied)
        self.assertEqual(code, 3, rejected)
        after = {path.name: path.read_bytes() for path in self.project.iterdir()}
        self.assertEqual(after, before)

    def test_a_summary_alias_cannot_overwrite_inspected_source(self):
        _, initial = self.audit()
        summary = Path(initial['ledger']).with_name('SUMMARY.md')
        summary.unlink()
        summary.hardlink_to(self.source)
        original = self.source.read_bytes()
        code, rejected = self.invoke('verify', '--run', initial['ledger'])
        self.assertEqual(code, 3, rejected)
        self.assertEqual(self.source.read_bytes(), original)

    def test_indexed_bytes_cannot_be_certified_with_different_working_tree_bytes(self):
        self.document_fixture()
        subprocess.run(['git', '-C', str(self.project), 'add', '-A'], check=True, capture_output=True)
        self.document.write_text('Inspect the changed project.\n', encoding='utf-8')
        _, result = self.audit()
        mismatch = [item for item in result['findings'] if item['rule_id'] == 'REQ-30'
                    and 'index' in item['message'].lower()]
        self.assertTrue(mismatch, result)

    def test_declared_test_arguments_may_repeat_or_be_empty_without_execution(self):
        sentinel = self.project / 'should-not-exist'
        self.plan['configurations'][0]['tests'][0]['argv'] = [
            sys.executable, '-B', '-c',
            'from pathlib import Path; Path("should-not-exist").write_text("unexpected execution")',
            '', 'same', 'same',
        ]
        self.save_plan()
        code, result = self.audit()
        self.assertEqual(code, 2, result)
        self.assertFalse(sentinel.exists())

    def test_code_docstrings_are_measured_as_documentation(self):
        text = ('Inspect the selected project and report each confirmed violation before '
                'requesting targeted repairs from the authorized coding agent for review today.')
        self.source.write_text('def explain():\n    """' + text + '"""\n    return 1\n', encoding='utf-8')
        _, result = self.audit()
        self.assertEqual(result['stats']['max_sentence_words'], 21)
        self.assertTrue([item for item in result['findings'] if item['rule_id'] == 'REQ-21'])

    def test_strict_plan_rejects_overrides_duplicate_keys_and_wrong_types(self):
        original = json.dumps(self.plan)
        cases = [
            original[:-1] + ',"thresholds":{"function_lines":999}}',
            original.replace('"version": 1', '"version": true'),
            original.replace('"version": 1', '"version": 1,"version": 1'),
            original.replace('"version": 1', '"version": NaN'),
        ]
        for value in cases:
            with self.subTest(value=value[:60]):
                self.plan_path.write_text(value, encoding='utf-8')
                code, result = self.audit()
                self.assertEqual(code, 3, result)
                self.assertFalse(self.runs.exists())

    def test_protected_history_is_not_compressed_and_cannot_change_before_baseline(self):
        history = self.project / 'History'
        history.mkdir()
        original = history / 'source.txt'
        original.write_text('Historical source.\n' * 121, encoding='utf-8')
        self.plan['protected'] = [{'path': 'History', 'kind': 'history', 'provenance': 'Known fixture owner source'}]
        self.save_plan()
        _, initial = self.audit()
        self.assertFalse([item for item in initial['findings'] if item['path'] == 'History/source.txt'])
        original.write_text('Changed source.\n', encoding='utf-8')
        _, result = self.invoke('verify', '--run', initial['ledger'])
        self.assertTrue([item for item in result['findings'] if item['rule_id'] == 'REQ-27' and item['status'] == 'fail'])

    def test_missing_rust_packages_are_unverified_instead_of_a_clean_scan(self):
        (self.project / 'sample.rs').write_text('fn main() {}\n', encoding='utf-8')
        completed = subprocess.run(
            [sys.executable, '-S', '-B', str(CLI), 'audit', '--project', str(self.project),
             '--mode', 'rust', '--scope', str(self.plan_path), '--runs-dir', str(self.runs)],
            capture_output=True, text=True, encoding='utf-8', check=False,
        )
        self.assertEqual(completed.returncode, 2)
        result = json.loads(completed.stdout)
        self.assertTrue([item for item in result['findings'] if item['rule_id'] == 'REQ-31' and item['status'] == 'unverified'])

    def test_native_unknown_alias_remains_unverified_after_consumer_review(self):
        alias = self.base / 'outside.py'
        alias.hardlink_to(self.source)
        _, initial = self.audit()
        unresolved = [item for item in initial['findings'] if item['rule_id'] == 'REQ-14'
                      and item.get('request_type') == 'capability']
        self.assertTrue(unresolved)
        self.assertEqual(self.source.read_bytes(), alias.read_bytes())

    def test_utf8_paths_round_trip_through_the_public_commands(self):
        moved = self.project / '日本語.py'
        self.source.rename(moved)
        self.source = moved
        self.plan['entrypoints'][0]['path'] = moved.name
        self.save_plan()
        code, result = self.audit()
        self.assertEqual(code, 2, result)
        self.assertTrue([item for item in result['findings'] if item['path'] == moved.name])

    def test_tracked_exhaust_is_distinguished_from_untracked_observations(self):
        self.document_fixture()
        log = self.project / 'trace.log'
        log.write_text('Observed fixture trace.\n', encoding='utf-8')
        _, result = self.audit()
        self.assertFalse([item for item in result['findings'] if item['rule_id'] == 'REQ-18' and item['status'] == 'fail'])
        subprocess.run(['git', '-C', str(self.project), 'add', '-A'], check=True, capture_output=True)
        _, result = self.audit()
        self.assertTrue([item for item in result['findings'] if item['rule_id'] == 'REQ-18' and item['status'] == 'fail'])

    def test_python_nesting_and_branch_profile_excludes_nested_callable_bodies(self):
        self.source.write_text(
            'def evaluate(a, b, values):\n'
            '    if a and b:\n'
            '        for value in values:\n'
            '            if value:\n'
            '                return value\n'
            '    def nested(flag):\n'
            '        return 1 if flag else 0\n'
            '    return nested(a)\n', encoding='utf-8',
        )
        _, result = self.audit()
        self.assertEqual(result['stats']['max_complexity'], 5)
        self.assertEqual(result['stats']['max_nesting'], 3)
        outer = next(item for item in result['stats']['function_measurements'] if item['symbol'] == 'evaluate')
        self.assertEqual(outer['metric_scope_boundaries'], [{'node_type': 'FunctionDef', 'start_line': 6, 'end_line': 7}])
        self.assertEqual(outer['binding_scope_boundaries'], outer['metric_scope_boundaries'])

    def test_binary_similarity_keeps_the_strict_boundary_and_depth_is_root_relative(self):
        first = self.project / 'first.bin'
        second = self.project / 'second.bin'
        first.write_bytes(bytes([255, 1, 2, 3, 4, 5, 6, 7, 8, 9]))
        second.write_bytes(bytes([255, 1, 2, 3, 4, 5, 6, 7, 100, 101]))
        _, result = self.audit()
        self.assertFalse([item for item in result['findings'] if item['rule_id'] == 'REQ-13'])
        second.write_bytes(bytes([255, 1, 2, 3, 4, 5, 6, 7, 8, 100]))
        deep = self.project / 'a' / 'b' / 'c' / 'd'
        deep.mkdir(parents=True)
        (deep / 'resource.dat').write_bytes(b'Unique deep fixture data.')
        _, result = self.audit()
        self.assertEqual([item['observed'] for item in result['findings'] if item['rule_id'] == 'REQ-13'], [0.9])
        self.assertEqual([item['observed'] for item in result['findings'] if item['rule_id'] == 'REQ-15'], [4])


    def test_unknown_debug_values_block_the_original_baseline(self):
        (self.project / 'DBG-broken.json').write_text('{broken', encoding='utf-8')
        _, result = self.audit()
        gaps = [item for item in result['findings'] if item['rule_id'] == 'REQ-19']
        self.assertTrue(any(item.get('baseline_blocking') for item in gaps))
        self.assertTrue(any(item.get('request_type') == 'capability' for item in gaps))

    def test_untyped_fences_cannot_hide_prose_and_typed_fences_match_delimiters(self):
        words = ' '.join('word' + str(index) for index in range(21)) + '.'
        (self.project / 'GUIDE.md').write_text('```\n' + words + '\n```\n', encoding='utf-8')
        _, result = self.audit()
        self.assertTrue(any(item['rule_id'] == 'REQ-21' for item in result['findings']))
        (self.project / 'GUIDE.md').write_text('````python\n```\n' + words + '\n````\nInspect files.\n', encoding='utf-8')
        _, result = self.audit()
        self.assertFalse(any(item['rule_id'] == 'REQ-21' for item in result['findings']))

    def test_declared_test_entrypoint_assertions_are_protected_without_filename_convention(self):
        self.source.rename(self.project / 'checks.py')
        (self.project / 'checks.py').write_text('assert 3 + 4 == 7\n', encoding='utf-8')
        self.plan['entrypoints'] = [{'path': 'checks.py', 'kind': 'test', 'configs': ['default']}]
        self.save_plan()
        _, result = self.audit()
        self.assertEqual(len(result['stats']['assertions']), 1)
        self.assertEqual(result['stats']['assertions'][0]['path'], 'checks.py')

    def test_emitted_module_locator_accepts_current_specific_evidence(self):
        _, result = self.audit()
        request = next(item for item in result['evidence_requests'] if item['rule_id'] == 'REQ-09')
        source_hash = hashlib.sha256(self.source.read_bytes()).hexdigest()
        event = evidence_event(
            result['snapshot_id'],
            'default',
            'baseline',
            'module-locator-fixture',
            'semantic_evidence',
            rule_ids=['REQ-09'],
            status='unverified',
            artifact={'path': 'main.py', 'source_sha256': source_hash, 'locator': request['locator']},
            rationale='The fixture executable still requires a module identity and entrypoint responsibility review.',
            evidence=[{'path': 'main.py', 'sha256': source_hash, 'locator': 'line:1'}],
        )
        code, response = self.invoke('record', '--run', result['ledger'], event=event)
        self.assertNotEqual(code, 3, response)
        self.assertEqual(response['accepted']['kind'], 'semantic_evidence')

    def test_rust_closure_expression_and_capture_consume_argument_values(self):
        self.source.unlink()
        (self.project / 'main.rs').write_text('fn f(x:u8){let use_x=||x;}\nfn g(){let h=|x:u8| x;}\n', encoding='utf-8')
        _, result = self.audit('rust')
        self.assertFalse(any(item['rule_id'] == 'REQ-02' and item['status'] == 'fail' for item in result['findings']))

    def test_missing_declared_roots_and_broken_external_children_remain_nonpassing(self):
        external = self.base / 'external.md'
        external.write_text('Preserve external evidence.\n', encoding='utf-8')
        self.plan['readable_external'] = [{'path': str(external), 'provenance': 'owned regression fixture'}]
        self.plan['entrypoints'].append({'path': 'missing.py', 'kind': 'executable', 'configs': ['default']})
        self.save_plan()
        (self.project / 'README.md').write_text('[Broken](../external.md/missing.txt)\n', encoding='utf-8')
        code, result = self.audit()
        self.assertEqual(code, 2)
        self.assertTrue(any(item['rule_id'] == 'REQ-31' and item['path'] == 'missing.py' for item in result['findings']))
        self.assertTrue(any(item['rule_id'] == 'REQ-14' and item['status'] == 'fail' for item in result['findings']))

    def test_reference_cycles_and_unselected_pointer_forms_are_explicit(self):
        (self.project / 'A.md').write_text('[Inspect B](B.md)\n', encoding='utf-8')
        (self.project / 'B.md').write_text('[Inspect A](A.md)\n', encoding='utf-8')
        self.plan['pointer_forms'] = []
        self.save_plan()
        _, result = self.audit()
        pointers = [item for item in result['findings'] if item['rule_id'] == 'REQ-14']
        self.assertTrue(any(item.get('request_type') == 'capability' for item in pointers))
        self.assertTrue(any(item['observed'] == 'reference cycle' for item in pointers))

    def test_nested_parameter_shadowing_does_not_consume_the_outer_input(self):
        self.source.write_text('def outer(value):\n    def inner(value):\n        return value\n    return inner(3)\n', encoding='utf-8')
        _, result = self.audit()
        unused = [item for item in result['findings'] if item['rule_id'] == 'REQ-02' and item['status'] == 'fail']
        self.assertEqual([(item['observed'], item['locator']) for item in unused], [('value', 'outer:1')])

    def test_each_configuration_requires_its_own_assertion_execution_coverage(self):
        self.source.write_text('assert 3 + 4 == 7\n', encoding='utf-8')
        self.plan['configurations'].append(json.loads(json.dumps(self.plan['configurations'][0])))
        self.plan['configurations'][1]['id'] = 'other'
        self.plan['entrypoints'][0]['configs'].append('other')
        self.plan['configurations'][0]['tests'][0]['argv'] = [sys.executable, '-B', '-c', 'import runpy; runpy.run_path("main.py"); print("source assertion executed")']
        self.plan['configurations'][1]['tests'][0]['argv'] = [sys.executable, '-B', '-c', 'print("runner started; source assertion not executed")']
        self.save_plan()
        _, result = self.audit()
        assertion = result['stats']['assertions'][0]['id']
        for config in self.plan['configurations']:
            command = config['tests'][0]['argv']
            started = datetime.now(timezone.utc).isoformat()
            executed = subprocess.run(command, cwd=self.project, capture_output=True, text=True, check=False)
            ended = datetime.now(timezone.utc).isoformat()
            event = evidence_event(
                result['snapshot_id'],
                config['id'],
                'baseline',
                'configuration-coverage-regression',
                'test_evidence',
                test_id='unit',
                command={'argv': command, 'cwd': str(self.project), 'environment': {
                    'started_at': started, 'ended_at': ended, 'execution_tool': 'actual subprocess.run'}},
                result={'status': 'pass', 'exit_code': executed.returncode,
                           'assertion_ids': [assertion] if config['id'] == 'default' else ['test:other:unit']},
                transcript={'stdout': executed.stdout, 'stderr': executed.stderr},
            )
            _, result = self.invoke('record', '--run', result['ledger'], event=event)
        self.assertTrue(any(item['rule_id'] == 'REQ-10' and isinstance(item['observed'], dict)
                            and item['observed'].get('configuration') == 'other' for item in result['findings']))
        self.assertFalse(result['baseline_frozen'])

    def test_inlined_comprehensions_preserve_reads_and_distinguish_shadowed_parameters(self):
        self.source.write_text(
            'def actual(events, configs):\n    return [len(events) for config in configs]\n'
            'def shadow(events, values):\n    return [events for events in values]\n', encoding='utf-8')
        _, result = self.audit()
        unused = [item for item in result['findings'] if item['rule_id'] == 'REQ-02' and item['status'] == 'fail']
        self.assertEqual([(item['observed'], item['locator']) for item in unused], [('events', 'shadow:3')])

    def test_unclosed_fences_are_incomplete_instead_of_silently_hiding_prose(self):
        (self.project / 'GUIDE.md').write_text('```python\n' + 'word ' * 21, encoding='utf-8')
        code, result = self.audit()
        self.assertEqual(code, 2)
        self.assertTrue(any(item['rule_id'] == 'REQ-31' and item.get('baseline_blocking') for item in result['findings']))

    def test_git_inventory_never_invokes_project_fsmonitor_or_clean_filters(self):
        subprocess.run(['git', '-C', str(self.project), 'init', '-q'], check=True, capture_output=True)
        subprocess.run(['git', '-C', str(self.project), 'add', '-A'], check=True, capture_output=True)
        sentinel = self.base / 'unexpected-execution.txt'
        hook = self.base / 'watcher.cmd'
        hook.write_text('@echo off\r\necho invoked > "' + str(sentinel) + '"\r\n', encoding='utf-8')
        subprocess.run(['git', '-C', str(self.project), 'config', 'core.fsmonitor', str(hook)], check=True, capture_output=True)
        subprocess.run(['git', '-C', str(self.project), 'config', 'filter.auditfixture.clean', str(hook)], check=True, capture_output=True)
        (self.project / '.gitattributes').write_text('*.py filter=auditfixture\n', encoding='utf-8')
        self.source.write_text('print("changed")\n', encoding='utf-8')
        code, result = self.audit()
        self.assertEqual(code, 2, result)
        self.assertFalse(sentinel.exists())

    def test_protected_native_identity_survives_even_when_replacement_bytes_match(self):
        protected = self.project / 'history.dat'
        protected.write_bytes(b'Preserve the native source identity.')
        self.plan['protected'] = [{'path': 'history.dat', 'kind': 'history', 'provenance': 'owned identity fixture'}]
        self.save_plan()
        _, initial = self.audit()
        original_object = protected.stat().st_ino
        replacement = self.base / 'replacement.dat'
        replacement.write_bytes(protected.read_bytes())
        replacement.replace(protected)
        self.assertNotEqual(protected.stat().st_ino, original_object)
        _, result = self.invoke('verify', '--run', initial['ledger'])
        self.assertTrue(any(item['rule_id'] == 'REQ-27' and item['status'] == 'fail' for item in result['findings']))

    def test_case_variants_preserve_requirements_and_validate_markdown_links(self):
        (self.project / 'requirements.MD').write_text('Preserve every declared assertion.\n', encoding='utf-8')
        (self.project / 'README.MD').write_text('[Inspect missing](missing.txt)\n', encoding='utf-8')
        self.plan['entrypoints'].append({'path': 'README.MD', 'kind': 'resource', 'configs': ['default']})
        self.save_plan()
        _, result = self.audit()
        self.assertTrue(any(item['kind'] == 'requirement' for item in result['stats']['assertions']))
        self.assertTrue(any(item['rule_id'] == 'REQ-14' and item['status'] == 'fail' for item in result['findings']))

    def test_uppercase_rust_sources_cannot_bypass_actual_runner_evidence(self):
        self.source.unlink()
        (self.project / 'MAIN.RS').write_text('fn main() {}\n', encoding='utf-8')
        self.plan['entrypoints'][0]['path'] = 'MAIN.RS'
        self.plan['configurations'][0]['tests'][0]['argv'] = [sys.executable, '-B', '-c', 'print("Python smoke only")']
        self.save_plan()
        _, initial = self.audit('rust')
        request = next(item for item in initial['evidence_requests'] if item.get('request_type') == 'test')
        code, rejected = self.submit_fixture_test(initial, request)
        self.assertEqual(code, 3)
        self.assertIn('Rust execution requires', rejected['error'])

    def test_project_fixture_attestation_refuses_changed_literal_content(self):
        self.document_fixture()
        _, result = self.audit()
        request = next(item for item in result['evidence_requests'] if item['rule_id'] == 'REQ-27')
        self.document.write_text('Replace the known fixture with unexpected instructions.\n', encoding='utf-8')
        with self.assertRaises(AssertionError):
            self.submit_fixture_semantic(result, request)

    def test_all_three_language_modes_keep_document_checks_active(self):
        self.source.write_text('def python_value(value):\n    return value\n', encoding='utf-8')
        (self.project / 'part.rs').write_text('fn rust_value(value:u8)->u8 { value }\n', encoding='utf-8')
        (self.project / 'GUIDE.md').write_text(' '.join('word' + str(i) for i in range(21)) + '.', encoding='utf-8')
        for mode, expected in [('python', 1), ('rust', 1), ('mixed', 2)]:
            with self.subTest(mode=mode):
                code, result = self.audit(mode)
                self.assertEqual(code, 2)
                self.assertEqual(result['stats']['functions'], expected)
                self.assertTrue(any(item['rule_id'] == 'REQ-21' for item in result['findings']))

    def test_reference_cycle_findings_are_stable_across_hash_seeds(self):
        links = {'A.md': ['B.md', 'C.md'], 'B.md': ['A.md', 'C.md'], 'C.md': ['A.md', 'B.md']}
        for name, targets in links.items():
            text = '\n'.join('[Inspect target](' + target + ')' for target in targets)
            (self.project / name).write_text(text, encoding='utf-8')
        observed = []
        for seed in ('1', '2', '3', '4', '5', '6'):
            completed = subprocess.run(
                [sys.executable, '-B', str(CLI), 'audit', '--project', str(self.project),
                 '--mode', 'python', '--scope', str(self.plan_path), '--runs-dir', str(self.runs)],
                env={**os.environ, 'PYTHONHASHSEED': seed}, capture_output=True,
                text=True, encoding='utf-8', check=False,
            )
            self.assertEqual(completed.returncode, 2)
            result = json.loads(completed.stdout)
            observed.append(sorted((item['path'], item['locator'], item['finding_id'])
                                   for item in result['findings'] if item['rule_id'] == 'REQ-14'
                                   and item['observed'] == 'reference cycle'))
        self.assertTrue(observed[0])
        self.assertTrue(all(value == observed[0] for value in observed[1:]))

    def test_verification_and_recovery_cannot_claim_unchanged_cleanup(self):
        self.document_fixture()
        _, initial = self.audit()
        code, result = self.finish_document_fixture(initial)
        self.assertEqual(code, 0)
        self.assertEqual(result['compliance_status'], 'pass')
        self.assertEqual(result['cleanup_status'], 'unchanged')
        self.assertFalse(result['cleanup_succeeded'])
        self.assertEqual(result['stats']['cleanup']['net_bytes'], 0)
        _, recovered = self.invoke('verify', '--run', result['ledger'], '--recover-to', self.base / 'child')
        _, child = self.invoke('verify', '--run', recovered['ledger'])
        self.assertFalse(child['cleanup_succeeded'])

    def test_cleanup_counts_test_growth_and_rejects_category_relabeling(self):
        from contracts import compare_snapshots
        from scope import capture
        from contracts import preserved_sources
        self.source.write_text('value = "hello"\nprint(value)\n', encoding='utf-8')
        doc = self.project / 'README.md'
        doc.write_text('Inspect the selected project carefully.\n', encoding='utf-8')
        before, _, _ = capture(self.project, 'python', self.plan)
        before = json.loads(json.dumps(before))
        self.source.write_text('print("hello")\n', encoding='utf-8')
        doc.write_text('Inspect the project.\n', encoding='utf-8')
        after, _, _ = capture(self.project, 'python', self.plan)
        self.assertEqual(compare_snapshots(before, after)['status'], 'eligible')
        test = self.project / 'test_growth.py'
        test.write_text('assert True\n' * 20, encoding='utf-8')
        self.plan['entrypoints'].append({'path': test.name, 'kind': 'test', 'configs': ['default']})
        grown, _, _ = capture(self.project, 'python', self.plan)
        self.assertEqual(compare_snapshots(before, grown)['status'], 'not_reduced')
        self.plan['entrypoints'][0]['kind'] = 'test'
        relabeled, _, _ = capture(self.project, 'python', self.plan)
        self.assertTrue(preserved_sources(relabeled, before))

    def test_file_review_preserves_all_source_items(self):
        self.source.write_text('def first(value):\n    return value\ndef second(other):\n    return other\n', encoding='utf-8')
        document = self.project / 'README.md'
        document.write_text('Inspect the project.\n\nPreserve useful behavior.\n', encoding='utf-8')
        _, result = self.audit()
        code = next(r for r in result['evidence_requests'] if r['rule_id'] == 'REQ-01')
        self.assertEqual(code['locator'], 'file')
        self.assertEqual({f['symbol'] for f in code['observed']['callables']}, {'first', 'second'})
        prose = [r for r in result['evidence_requests'] if r['rule_id'] == 'REQ-22']
        self.assertEqual(len(prose), 1)
        passages = prose[0]['observed']['passages']
        self.assertEqual([p['text'] for p in passages], ['Inspect the project.', 'Preserve useful behavior.'])
        self.assertEqual([p['locator'].split(':')[1] for p in passages], ['1', '3'])

    def test_compact_and_summary_round_trip(self):
        self.source.write_text('def one(value):\n    return value\n\ndef two():\n    return 2\n', encoding='utf-8')
        (self.project / 'notes.md').write_text('Check Ω.\n\nKeep this.\n', encoding='utf-8')
        code, full = self.audit()
        arguments = ('verify', '--run', full['ledger'])
        status, compact = self.invoke(*arguments, '--compact')
        self.assertEqual(status, code)
        from views import unpack
        packed_code, packed = self.invoke(*arguments, '--packed')
        self.assertEqual(packed_code, code)
        self.assertEqual(packed['view'], 'packed-v1')
        self.assertEqual(unpack(packed), compact)
        self.assertEqual(self.invoke(*arguments, '--packed', '--summary')[0], 3)
        self.assertEqual(compact.pop('view'), 'compact-v1')
        manifests = compact.pop('manifests')
        for item in compact['findings'] + compact['resolved_findings']:
            if 'manifest_refs' in item:
                entries = list(map(manifests.__getitem__, item.pop('manifest_refs')))
                field = item.pop('manifest_field')
                if field is None:
                    item['observed'] = entries
                else:
                    item['observed'][field] = entries
        index = {item['finding_id']: item for item in compact['findings']}
        compact['evidence_requests'] = [index[i] for i in compact.pop('evidence_request_ids')]
        self.assertEqual(compact, full)
        self.assertEqual(sum(m.get('text') == 'Check Ω.' for m in manifests), 1)
        status, brief = self.invoke(*arguments, '--summary')
        self.assertEqual(status, code)
        for field in ('snapshot_id', 'baseline_frozen', 'cleanup_status', 'compliance_status',
                      'cleanup_succeeded', 'status', 'rule_inventory', 'ledger'):
            self.assertEqual(brief[field], full[field])
        self.assertEqual(brief['request_count'], len(full['evidence_requests']))
        self.assertNotIn('findings', brief)
        self.assertNotIn('assertions', brief['stats'])
        self.assertEqual(self.invoke(*arguments, '--compact', '--summary')[0], 3)

    def test_compact_record_and_summary_recovery(self):
        self.document_fixture()
        _, initial = self.audit()
        request = next(r for r in initial['evidence_requests'] if r.get('request_type') == 'semantic')
        invoke = self.invoke
        _, recorded = self.submit_fixture_semantic(initial, request, '--compact')
        self.assertEqual(recorded['view'], 'compact-v1')
        self.assertEqual(recorded['accepted']['count'], 1)
        self.assertTrue(recorded['resolved_findings'])
        _, current = invoke('verify', '--run', initial['ledger'])
        code, full = self.finish_document_fixture(current)
        self.assertEqual(code, 0)
        code, brief = invoke('verify', '--run', full['ledger'], '--summary',
                             '--recover-to', self.base / 'child')
        self.assertIn('recovered_from', brief)
        self.assertTrue(brief['baseline_frozen'])
        self.assertFalse(brief['cleanup_succeeded'])

    def test_compact_collision_falls_back_to_full(self):
        from audit import response_view
        entry = dict(finding_id='same', status='unverified')
        full = dict(findings=[entry, entry], evidence_requests=[entry, entry])
        self.assertIs(response_view(full, False), full)

    def save_plan(self):
        self.plan_path.write_text(json.dumps(self.plan), encoding='utf-8')

if __name__ == '__main__':
    unittest.main()
