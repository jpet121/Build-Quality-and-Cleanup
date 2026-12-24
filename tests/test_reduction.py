"""Exercise a real reduction with identical checks on each side of the freeze."""
import hashlib
import unittest
import test_cli


class Reduction(unittest.TestCase):
    def test_shorter_instruction(self):
        flow = test_cli.ProjectFlow()
        flow.setUp()
        self.addCleanup(flow.tearDown)
        flow.document_fixture()
        flow.plan['configurations'][0]['tests'][0]['argv'][-1] = (
            'from pathlib import Path; '
            'assert Path("README.md").read_text().split() in '
            '[["Inspect","the","selected","project."],["Inspect","selected","project."]]; '
            'print("inspection instruction preserved")'
        )
        flow.save_plan()
        code, baseline = flow.finish_document_fixture(flow.audit()[1])
        self.assertEqual(code, 0)
        self.assertFalse(baseline['cleanup_succeeded'])
        flow.document.write_text('Inspect selected project.\n', encoding='utf8')

        def review(result, request):
            self.assertEqual(flow.document.read_text(), 'Inspect selected project.\n')
            path = request['path']
            self.assertIn(path, ('@project', 'README.md'))
            sha = hashlib.sha256(flow.document.read_bytes()).hexdigest()
            key = result['snapshot_id']
            event = test_cli.evidence_event(
                key, request['configuration_ids'][0], request['phase'],
                'inspection-instruction-review', 'semantic_evidence',
                rule_ids=[request['rule_id']], status='pass',
                artifact=dict(path=path, source_sha256=key if path=='@project' else sha,
                              locator=request['locator']),
                rationale='README line one drops only the article. The imperative still directs inspection of the selected project.',
                evidence=[dict(path='README.md', sha256=sha, locator='line:1')])
            return flow.invoke('record', '--run', result['ledger'], event=event)

        flow.submit_fixture_semantic = review
        _, changed = flow.invoke('verify', '--run', baseline['ledger'])
        self.assertFalse(changed['cleanup_succeeded'])
        code, final = flow.finish_document_fixture(changed)
        self.assertEqual(code, 0, final['findings'])
        self.assertTrue(final['cleanup_succeeded'])
