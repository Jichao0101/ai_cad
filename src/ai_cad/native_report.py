"""原生报告契约；完整结束、宿主身份与记录数量必须一致。"""
import json


def read_report(path, returncode, expected_host_pid=None):
    if returncode != 0:
        raise RuntimeError(f'Native sketch inspection failed with exit code {returncode}; inspect native log/report')
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
    if expected_host_pid is not None:
        if not rows or rows[0] != {'record': 'host', 'pid': expected_host_pid}:
            raise ValueError('Native report host does not match bound CATIA')
        rows = rows[1:]
    if not rows or rows[-1].get('record') != 'completion' or rows[-1].get('complete') is not True:
        raise ValueError('Native sketch report is incomplete: ' + str(rows[-1].get('error', 'missing completion') if rows else 'empty report'))
    if any(row.get('record') not in {'sketch', 'offset', 'sketch_position'} for row in rows[:-1]):
        raise ValueError('Unexpected native record or early completion')
    offsets = [row for row in rows[:-1] if row['record'] == 'offset']
    if type(rows[-1].get('offset_count')) is not int or rows[-1]['offset_count'] != len(offsets):
        raise ValueError('Native offset count mismatch')
    return rows

