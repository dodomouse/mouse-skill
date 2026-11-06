"""Behavior checks for fixed-source integrity and conservative upgrade decisions."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('external_integrations_test', ROOT / 'scripts/external_skill_integrations.py')
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def source():
    return {'id': 'sample', 'owner': 'wuyong-sample', 'state': 'integrated', 'source_type': 'github',
            'repository_slug': 'owner/sample', 'pin': {'version': '1.0', 'commit': 'a' * 40},
            'upstream_runtime_paths': ['SKILL.md', 'scripts/', 'references/'],
            'integrated_files': [{'path': 'runtime.py', 'sha256': hashlib.sha256(b'print(1)\n').hexdigest()}],
            'capabilities': [{'id': 'run', 'entrypoint': 'runtime.py', 'execution': 'local_code'}]}


class SourceIntegrationTests(unittest.TestCase):
    def test_source_integrity_checks_real_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'runtime.py').write_bytes(b'print(1)\n')
            catalog = {'sources': [source()]}
            self.assertEqual(MODULE.verify(catalog, root)['status'], 'pass')
            (root / 'runtime.py').write_bytes(b'print(2)\n')
            self.assertEqual(MODULE.verify(catalog, root)['status'], 'blocked')

    def test_reference_only_is_not_an_integrated_capability(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'catalog.json'
            entry = source()
            entry['state'] = 'reference-only'
            path.write_text(json.dumps({'schema_version': 'wuyong-external-skill-integrations/v1', 'sources': [entry]}))
            with self.assertRaises(MODULE.IntegrationError):
                MODULE.load_catalog(path)

    def test_unsafe_paths_do_not_escape_or_follow_links(self):
        with tempfile.TemporaryDirectory() as directory:
            for value in ('../secret', '/root/file', 'C:/file', 'x/../file', 'x\\file'):
                with self.assertRaises(MODULE.IntegrationError):
                    MODULE.relative_file(Path(directory), value)

    def test_same_commit_is_current(self):
        result = MODULE.classify_update(source(), {'commit': 'a' * 40, 'changed_files': []})
        self.assertFalse(result['needs_reintegration'])
        self.assertEqual(result['assessment'], 'up_to_date')

    def test_same_version_different_runtime_commit_needs_integration(self):
        result = MODULE.classify_update(source(), {'commit': 'b' * 40, 'version': '1.0', 'changed_files': ['scripts/runtime.py']})
        self.assertEqual(result['assessment'], 'reintegration_required')

    def test_skill_markdown_is_runtime_not_maintenance_documentation(self):
        for path in ('SKILL.md', 'references/editing-guide.md'):
            result = MODULE.classify_update(source(), {'commit': 'b' * 40, 'changed_files': [path]})
            self.assertTrue(result['needs_reintegration'])

    def test_maintenance_documentation_only_can_retain_pin(self):
        result = MODULE.classify_update(source(), {'commit': 'b' * 40, 'changed_files': ['README.md', 'CHANGELOG.md']})
        self.assertEqual(result['assessment'], 'documentation_only')
        self.assertFalse(result['active_pin_modified'])

    def test_license_change_requires_separate_review(self):
        result = MODULE.classify_update(source(), {'commit': 'b' * 40, 'changed_files': ['LICENSE', 'SKILL.md']})
        self.assertEqual(result['assessment'], 'license_review_required')

    def test_truncated_missing_and_unknown_diffs_do_not_claim_no_upgrade(self):
        for candidate in ({'commit': 'b' * 40}, {'commit': 'b' * 40, 'changed_files': [], 'diff_truncated': True},
                          {'commit': 'b' * 40, 'changed_files': ['package.json']}):
            self.assertTrue(MODULE.classify_update(source(), candidate)['needs_reintegration'])

    def test_network_failure_is_unverified_and_preserves_lock(self):
        entry = source()
        original = json.dumps(entry, sort_keys=True)
        def unavailable(_source):
            raise OSError('offline')
        result = MODULE.check_updates({'sources': [entry]}, fetch=unavailable)
        self.assertEqual(result['status'], 'partial')
        self.assertIsNone(result['sources'][0]['needs_reintegration'])
        self.assertEqual(json.dumps(entry, sort_keys=True), original)

    def test_compare_renames_check_old_and_new_path(self):
        entry = source()
        def fetch(url):
            if '/commits/' in url:
                return {'sha': 'b' * 40}
            return {'files': [{'filename': 'docs/archive.md', 'previous_filename': 'SKILL.md'}]}
        candidate = MODULE.fetch_candidate(entry, fetch=fetch)
        self.assertIn('SKILL.md', candidate['changed_files'])
        self.assertTrue(MODULE.classify_update(entry, candidate)['needs_reintegration'])

    def test_network_url_is_not_caller_controlled(self):
        for url in ('http://api.github.com/repos/x/y', 'https://localhost/a', 'https://user:secret@api.github.com/a'):
            with self.assertRaises(MODULE.IntegrationError):
                MODULE._fetch_json(url)

    def test_filenames_without_a_real_candidate_identity_are_unverified(self):
        for candidate in ({'changed_files': ['README.md']}, {'commit': 'bad', 'changed_files': ['README.md']},
                          {'commit': int('1' * 40), 'changed_files': ['README.md']}):
            result = MODULE.classify_update(source(), candidate)
            self.assertEqual(result['assessment'], 'unverified')
            self.assertIsNone(result['needs_reintegration'])


if __name__ == '__main__':
    unittest.main()
