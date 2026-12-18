import unittest
import views


class SavedViews(unittest.TestCase):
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
