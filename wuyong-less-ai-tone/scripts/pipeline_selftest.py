"""Pipeline orchestration units; callback stubs do not attest model quality."""
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import prose_pipeline as pipeline


def fake_owner():
    return types.SimpleNamespace(
        build_operation=lambda profile, request: {
            'profile_id': profile, 'source_identity': {'version': 'test-only'},
            'instructions': 'Full instructions supplied by a fixture; not a real editor backend.',
            'phases': [{'id': 'draft'}, {'id': 'audit'}, {'id': 'final'}]},
        validate_operation_result=lambda profile, request, result: []
    )


class PipelineTests(unittest.TestCase):
    def test_revision_mode_uses_only_the_ledger_owner(self):
        request = pipeline.normalize_request({"text": "修订稿原文。", "operation": "revision"})
        self.assertEqual(request["profiles"], ["shuorenhua"])
        self.assertTrue(request["revision_mode"])
        self.assertEqual(request["operation"], "rewrite")
        with self.assertRaises(pipeline.PipelineError):
            pipeline.normalize_request({"text": "原文。", "revision_mode": True, "profiles": ["shuorenhua", "humanizer-zh"]})

    def test_prepare_is_explicitly_incomplete(self):
        with patch.object(pipeline, '_owner', return_value=fake_owner()):
            result = pipeline.build_program({'text': 'Hello', 'profiles': ['humanizer']})
        self.assertFalse(result['execution_completed'])
        self.assertEqual(result['status'], 'requires_host_model')

    def test_execution_really_calls_every_declared_phase(self):
        seen = []
        def generate(request):
            seen.append(request['phase']['id'])
            return {'text': 'Service saves every 10 seconds.'} if request['phase']['id'] != 'audit' else {'findings': []}
        with patch.object(pipeline, '_owner', return_value=fake_owner()):
            result = pipeline.execute_pipeline({'text': 'Service saves every 10 seconds.', 'profiles': ['humanizer']}, generate)
        self.assertEqual(seen, ['draft', 'audit', 'final'])
        self.assertEqual(result['host_model_calls'], 3)
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(result['semantic_preservation'], 'unverified')

    def test_missing_backend_is_not_a_rewrite(self):
        with self.assertRaises(pipeline.PipelineError):
            pipeline.execute_pipeline({'text': 'x'}, None)

    def test_refused_model_phase_is_not_faked(self):
        with patch.object(pipeline, '_owner', return_value=fake_owner()):
            with self.assertRaises(pipeline.PipelineError):
                pipeline.execute_pipeline({'text': 'x', 'profiles': ['humanizer']}, lambda r: {'status': 'unavailable'})

    def test_numeric_mutation_is_blocked(self):
        with patch.object(pipeline, '_owner', return_value=fake_owner()):
            result = pipeline.execute_pipeline({'text': 'Supports 10 users.', 'profiles': ['humanizer']}, lambda r: {'text': 'Supports 11 users.'})
        self.assertEqual(result['status'], 'blocked')
        self.assertIn('protected literals changed', result['validation_errors'])

    def test_plain_quotation_can_change_without_weakening_explicit_freeze(self):
        request = {'protected_text': []}
        self.assertEqual(pipeline.literal_guard('She called it “a truly remarkable experience”.', 'She called it “useful”.', request)['status'], 'pass')
        request['protected_text'] = ['“a truly remarkable experience”']
        self.assertEqual(pipeline.literal_guard('She called it “a truly remarkable experience”.', 'She called it “useful”.', request)['status'], 'blocked')

    def test_program_code_stays_literal_but_plaintext_fence_can_be_rewritten(self):
        code = '```python\nprint("hello")\n```'
        self.assertEqual(pipeline.literal_guard(code, code.replace('hello', 'goodbye'), {})['status'], 'blocked')
        prose = '```text\nIt is important to note that this helps.\n```'
        self.assertEqual(pipeline.literal_guard(prose, '```text\nThis helps.\n```', {})['status'], 'pass')

    def test_annotation_defaults_to_supported_operation_only(self):
        result = pipeline.normalize_request({'text': '原文', 'operation': 'annotation'})
        self.assertEqual(result['profiles'], ['shuorenhua'])

    def test_audit_does_not_replace_the_source(self):
        with patch.object(pipeline, '_owner', return_value=fake_owner()):
            result = pipeline.execute_pipeline({'text': 'Source.', 'operation': 'audit', 'profiles': ['humanizer']}, lambda r: {'text': 'Edited.'})
        self.assertEqual(result['final_text'], 'Source.')

    def test_phase_binding_mismatch_is_rejected(self):
        import io
        fake_stdin = types.SimpleNamespace(buffer=io.BytesIO(b'{"program_sha256":"wrong","phase_id":"draft","profile_id":"humanizer","result":{}}\n'))
        with patch.object(sys, 'stdin', fake_stdin), patch('builtins.print'):
            with self.assertRaises(pipeline.PipelineError):
                pipeline._jsonl_model({'program_sha256': 'expected', 'profile_id': 'humanizer', 'phase': {'id': 'draft'}})

    def test_editable_range_rebases_and_frozen_suffix_stays_frozen(self):
        seen = []
        def generate(request):
            seen.append(request['data']['request']['editable_ranges'])
            if request['profile_id'] == 'shuorenhua':
                return {'text': 'prefix b suffix'}
            return {'text': 'prefix c badfix'}
        with patch.object(pipeline, '_owner', return_value=fake_owner()):
            with self.assertRaisesRegex(pipeline.PipelineError, 'outside'):
                pipeline.execute_pipeline({'text': 'prefix aaaaa suffix', 'profiles': ['shuorenhua', 'humanizer-zh'],
                                           'editable_ranges': [{'start': 7, 'end': 12}]}, generate)
        self.assertEqual(seen[3], [{'start': 7, 'end': 8}])

    def test_every_required_phase_must_actually_return_its_fields(self):
        owner = fake_owner()
        owner.build_operation = lambda profile, request: {
            'profile_id': profile, 'instructions': 'fixture', 'phases': [
                {'id': 'draft', 'required_result_fields': ['text']}, {'id': 'final', 'required_result_fields': ['text']}]}
        with patch.object(pipeline, '_owner', return_value=owner):
            with self.assertRaisesRegex(pipeline.PipelineError, 'missing required field text'):
                pipeline.execute_pipeline({'text': 'Source.', 'profiles': ['humanizer']}, lambda r: {})

    def test_required_phase_values_are_typed_actual_outputs(self):
        operation = {'output_contract': {}}
        for field, value in [('text', 17), ('edits', {}), ('annotations', 'none'), ('findings', 0), ('counts', [])]:
            with self.subTest(field=field):
                errors = pipeline._phase_errors(operation, {'id': 'draft', 'required_result_fields': [field]}, {field: value})
                self.assertTrue(errors)
        self.assertTrue(pipeline._phase_errors(operation, {'id': 'draft', 'required_result_fields': ['text']}, {'text': 'x\x00y'}))

    def test_result_hashes_and_final_output_chain_are_checked(self):
        with patch.object(pipeline, '_owner', return_value=fake_owner()):
            request = {'text': 'Source.', 'profiles': ['humanizer']}
            result = pipeline.execute_pipeline(request, lambda r: {'text': 'Source.'})
            program = pipeline.build_program(request)
            result['program_sha256'] = 'wrong'
            result['request_sha256'] = 'wrong'
            result['final_text'] = 'Unrelated output.'
            errors = pipeline.validate_result(program, result)
        self.assertTrue(any('program hash mismatch' in e for e in errors))
        self.assertTrue(any('request hash mismatch' in e for e in errors))
        self.assertTrue(any('final profile output' in e for e in errors))

    def test_unclosed_code_fence_preserves_the_remainder(self):
        original = '```python\nprint("hello")'
        self.assertEqual(pipeline.literal_guard(original, original.replace('hello', 'goodbye'), {})['status'], 'blocked')

    def test_ambiguous_interior_frozen_gap_does_not_guess_a_new_range(self):
        with self.assertRaisesRegex(pipeline.PipelineError, 'ambiguous'):
            pipeline._remap_ranges('x a GAP b z', 'x a GAP GAP b z', [{'start': 2, 'end': 3}, {'start': 8, 'end': 9}])

    def test_callback_cannot_mutate_the_authorized_request(self):
        def generate(request):
            request['data']['request']['protected_text'] = []
            return {'text': 'Other.'}
        with patch.object(pipeline, '_owner', return_value=fake_owner()):
            result = pipeline.execute_pipeline({'text': 'Source.', 'profiles': ['humanizer'], 'protected_text': ['Source.']}, generate)
        self.assertEqual(result['status'], 'blocked')


if __name__ == '__main__':
    unittest.main()
