"""执行端文档归属及双重失败契约；COM替身不代表宿主验收。"""
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, patch

from ai_cad.steering_wheel import cad_execution, runtime


class DocumentCleanupTests(unittest.TestCase):
    def test_owned_document_closes_after_success(self):
        doc = Mock()
        with cad_execution._owned_document(doc) as owned:
            self.assertIs(owned, doc)
            doc.Close.assert_not_called()
        doc.Close.assert_called_once()

    def test_primary_failure_survives_close_failure(self):
        doc = Mock()
        doc.Close.side_effect = RuntimeError('close unavailable')
        primary = ValueError('invalid geometry')
        with self.assertRaises(ValueError) as caught:
            with cad_execution._owned_document(doc):
                raise primary
        self.assertIs(caught.exception, primary)
        self.assertEqual(primary.cad_cleanup[0]['status'], 'close_failed')
        self.assertEqual(primary.cad_cleanup[0]['error'], 'close unavailable')

    def test_cleanup_success_is_attached_to_primary_failure(self):
        doc = Mock()
        with self.assertRaisesRegex(ValueError, 'construction') as caught:
            with cad_execution._owned_document(doc):
                raise ValueError('construction')
        self.assertEqual(caught.exception.cad_cleanup[0]['status'], 'closed')

    def test_close_failure_after_success_is_not_swallowed(self):
        doc = Mock()
        doc.Close.side_effect = RuntimeError('close unavailable')
        with self.assertRaisesRegex(RuntimeError, 'close unavailable') as caught:
            with cad_execution._owned_document(doc):
                pass
        self.assertEqual(caught.exception.cad_cleanup[0]['status'], 'close_failed')

    def test_wrong_document_is_neither_used_nor_closed(self):
        doc = Mock(FullName=str(Path('user.CATPart').resolve()))
        with self.assertRaisesRegex(ValueError, 'different open document') as caught:
            with cad_execution._owned_document(doc, Path('generated.CATPart')):
                self.fail('Ownership rejection must precede mutation')
        doc.Close.assert_not_called()
        self.assertEqual(caught.exception.cad_cleanup[0]['status'], 'ownership_unverified')

    def test_interrupted_close_is_not_recorded_as_closed(self):
        doc = Mock()
        doc.Close.side_effect = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt) as caught:
            with cad_execution._owned_document(doc):
                pass
        self.assertEqual(caught.exception.cad_cleanup[0]['status'], 'close_failed')

    def test_all_owned_documents_are_attempted_and_original_error_preserved(self):
        docs = [Mock(), Mock(), Mock()]
        docs[0].Close.side_effect = RuntimeError('first close failed')
        docs[2].Close.side_effect = RuntimeError('last close failed')
        primary = ValueError('import failed')
        with self.assertRaises(ValueError) as caught:
            with ExitStack() as stack:
                for doc in docs:
                    stack.enter_context(cad_execution._owned_document(doc))
                raise primary
        self.assertIs(caught.exception, primary)
        for doc in docs:
            doc.Close.assert_called_once()
        self.assertEqual([r['status'] for r in primary.cad_cleanup],
                         ['close_failed', 'closed', 'close_failed'])

    def test_runtime_persists_primary_and_cleanup_errors(self):
        definition = runtime.read(Path(__file__).parent/'fixtures/steering_baffle_flow.json')
        definition['steps'] = definition['steps'][:1]
        doc = Mock()
        doc.Close.side_effect = RuntimeError('close failed')
        def fail(*args):
            with cad_execution._owned_document(doc):
                raise ValueError('construction failed')
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(cad_execution, 'execute', side_effect=fail):
                folder, state = runtime.start(definition, {}, directory)
            saved = runtime.read(folder/'state.json')
        self.assertEqual(saved['status'], 'execution_error')
        self.assertEqual(saved['error'], 'construction failed')
        self.assertEqual(saved['completed'], [])
        self.assertEqual(saved['executions'][-1]['cleanup'][0]['error'], 'close failed')

    def test_execution_branch_preserves_build_error_and_closes_only_matching_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            source = folder/'source.CATPart'
            source.write_bytes(b'original')
            for matching in (True, False):
                with self.subTest(matching=matching):
                    target = folder/('target-'+str(matching)+'.CATPart')
                    doc = Mock(FullName=str(target if matching else source))
                    doc.Close.side_effect = RuntimeError('close failed')
                    app = Mock()
                    app.Documents.Open.return_value = doc
                    with patch.object(cad_execution.cad_session,'connect',return_value=app), \
                         patch.object(cad_execution.edge_fillet,'create',side_effect=ValueError('build failed')) as build:
                        with self.assertRaises(ValueError) as caught:
                            cad_execution.execute(folder,{'operation':'edge_fillet'}, {},
                                                  {'source':{'file':source.name}}, target)
                    if matching:
                        self.assertEqual(str(caught.exception),'build failed')
                        build.assert_called_once()
                        doc.Close.assert_called_once()
                    else:
                        build.assert_not_called()
                        doc.Close.assert_not_called()
                    doc.Save.assert_not_called()
                    self.assertEqual(source.read_bytes(),b'original')


if __name__ == '__main__':
    unittest.main()
