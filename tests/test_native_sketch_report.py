import json
import tempfile
import unittest
from pathlib import Path
from tests.cad.inspect_native_sketch_offsets import read_report


class NativeSketchReportTests(unittest.TestCase):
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
