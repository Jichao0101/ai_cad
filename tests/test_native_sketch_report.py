import json
import tempfile
import unittest
from pathlib import Path
from tests.cad.inspect_native_sketch_offsets import read_report


class NativeSketchReportTests(unittest.TestCase):
    def test_surface_settings_require_consistent_summary(self):
        surface = {'record': 'surface_offset', 'offset_type': 0, 'suppress_mode': 0,
                   'regularization_type': 0, 'tricky_face_count': 50}
        end = {'record': 'completion', 'complete': True, 'offset_count': 0}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'surface.jsonl'
            rows = [surface, {'record': 'surface_offset_summary', 'count': 1}, end]
            path.write_text('\n'.join(map(json.dumps, rows)), encoding='utf-8')
            self.assertEqual(read_report(path, 0), rows)
            for summary in [[], [{'record': 'surface_offset_summary', 'count': 2}],
                            [{'record': 'surface_offset_summary', 'count': True}]]:
                path.write_text('\n'.join(map(json.dumps, [surface]+summary+[end])), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'surface offset count'):
                    read_report(path, 0)

    def test_host_report_requires_matching_pid_and_complete_body(self):
        rows = [{'record': 'host', 'pid': 123},
                {'record': 'completion', 'complete': True, 'offset_count': 0}]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'host.jsonl'
            path.write_text('\n'.join(json.dumps(r) for r in rows), encoding='utf-8')
            self.assertEqual(read_report(path, 0, expected_host_pid=123), rows[1:])
            with self.assertRaisesRegex(ValueError, 'host'):
                read_report(path, 0, expected_host_pid=456)
            with self.assertRaises(ValueError):
                read_report(path, 0)

    def test_truncated_failed_and_inconsistent_reports_are_rejected(self):
        offset = {'record': 'offset'}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'report.jsonl'
            for rows in [[], [offset], [{'record': 'completion', 'complete': False}],
                         [offset, {'record': 'completion', 'complete': True, 'offset_count': 2}],
                         [{'record': 'completion', 'complete': True, 'offset_count': 0}, offset]]:
                path.write_text('\n'.join(json.dumps(row) for row in rows), encoding='utf-8')
                with self.assertRaises(ValueError):
                    read_report(path, 0)
            with self.assertRaises(RuntimeError):
                read_report(path, 1)

    def test_complete_report_preserves_signed_unit_text_and_reference(self):
        rows = [{'record': 'sketch', 'sketch': {'alias': '样件截面'}},
                {'record': 'offset', 'value_text': '-6.2mm', 'reference': {'native_name': 'Curve.2'}},
                {'record': 'completion', 'complete': True, 'offset_count': 1}]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'report.jsonl'
            path.write_text('\n'.join(json.dumps(row) for row in rows), encoding='utf-8')
            self.assertEqual(read_report(path, 0), rows)


if __name__ == '__main__':
    unittest.main()
