import unittest
import views
import evidence
import common
from python_syntax import PythonFacts
from pathlib import Path
from tempfile import TemporaryDirectory
from text_checks import word_tokens


class SavedViews(unittest.TestCase):
    def test_word_boundaries_preserve_internal_connectors(self):
        text = "‘alpha’ café—βeta rock’n’roll 3‑D a--b"
        self.assertEqual(word_tokens(text), ['alpha', 'café', 'βeta', 'rock’n’roll', '3‑D', 'a', 'b'])

    def test_round_trip(self):
        data = dict(view='compact-v1', findings=[
            dict(finding_id='one', rule_id='A', manifest_refs=[1, 1]),
            dict(finding_id='two', rule_id='B', extra=None)],
            resolved_findings=[dict(finding_id='old', rule_id='A')],
            manifests=['private', 'needed'], evidence_request_ids=['two', 'one'],
            stats=dict(assertions=[dict(x=1)], function_measurements=[]),
            cleanup_succeeded=False)
        packed = views.pack(data)
        self.assertEqual(views.unpack(packed), data)
        part = views.select(data, 'rule_id', 'A')
        self.assertEqual(part['manifests'], {'1': 'needed'})
        self.assertEqual(part['evidence_request_ids'], ['one'])
        self.assertEqual(part['resolved_findings'], data['resolved_findings'])
        self.assertFalse(part['cleanup_succeeded'])
        self.assertEqual(views.select(data, 'stat', 'assertions')['stats']['assertions'], [dict(x=1)])
        self.assertEqual(views.select(data, 'finding_id', 'two')['findings'], [data['findings'][1]])
        packed['request_rows'] = [-1]
        with self.assertRaises(ValueError):
            views.unpack(packed)
        with self.assertRaises(ValueError):
            views.unpack(part)
        with self.assertRaises(ValueError):
            views.select(data, 'rule_id', 'missing')


    def test_bundled_profiles_match_pinned_bytes(self):
        folder = Path(__file__).resolve().parents[1] / 'profiles'
        self.assertTrue((folder / 'ACCEPTANCE_EXAMPLES.md').is_file())
        self.assertEqual(views.profiles(folder)['verified_profiles'], views.PROFILES)

    def test_profile_directory_and_missing_files(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, 'Missing'):
                views.profiles(root)
            first = next(iter(views.PROFILES))
            (root / first).write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, first):
                views.profiles(root)

    def test_phase_and_snapshot_boundaries(self):
        row = dict(artifact=dict(path='a', locator='file'), phase='baseline',
                   snapshot_id='original', configuration_id='x', rule_ids=['REQ-01'])
        events = [dict(kind='semantic_evidence', payload=row)]
        self.assertFalse(evidence.evidence_index(events, 'new', 'candidate', True))
        self.assertFalse(evidence.evidence_index(events, 'original', 'candidate', False))
        selected = evidence.evidence_index(events, 'original', 'candidate', True)
        self.assertEqual(selected['REQ-01', 'a', 'file']['x'], row)

    def test_review_scope_uses_only_required_configurations(self):
        snap = dict(configuration=dict(configurations=[dict(id='x'), dict(id='y')]))
        finding = dict(path='a', locator='file', status='unverified', rule_id='REQ-01')
        keys = evidence.review_keys(snap, 'new', [finding], None)
        self.assertEqual(keys['REQ-01', 'a', 'file'], {'x', 'y'})
        finding.update(rule_id='REQ-22')
        keys = evidence.review_keys(snap, 'new', [finding], {'snapshot_id': 'old'})
        self.assertEqual(keys['REQ-22', 'a', 'file'], {'x'})

    def test_duplicate_and_unknown_missing_columns(self):
        data = views.table([{}, {'a': 1}])
        data['absent']['a'].append(0)
        with self.assertRaises(ValueError):
            views.expand(data)
        data['absent'] = {'unknown': []}
        with self.assertRaises(ValueError):
            views.expand(data)


    def test_json_key_collisions(self):
        self.assertEqual(common.unique_pairs([('a', None), ('A', 0)]), {'a': None, 'A': 0})
        with self.assertRaisesRegex(ValueError, 'Duplicate JSON key'):
            common.unique_pairs([('a', None), ('a', False)])
        with self.assertRaisesRegex(ValueError, 'Duplicate JSON key'):
            common.strict_json('{"outer":{"a":1,"a":1}}')

    def test_elif_and_explicit_else_nesting(self):
        prefix = "def f(x):\n    if x:\n        pass\n"
        sibling = prefix + "    elif not x:\n        pass\n"
        nested = prefix + "    else:\n        if not x:\n            pass\n"
        for source, depth in ((sibling, 1), (nested, 2)):
            facts = PythonFacts(source, 'fixture.py').facts['functions'][0]
            self.assertEqual(facts['nesting'], depth)
            self.assertEqual(facts['complexity'], 3)
