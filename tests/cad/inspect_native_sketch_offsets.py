"""显式运行CAA只读草图解析；独立会话，不绑定或修改交互CATIA。

本入口用于复杂截面所缺原生参数的集成验证，不登记为可用生产工序。
只创建新的运行目录，原件前后哈希一致且原生完成记录有效才接受结果。
"""
import argparse
import hashlib
import importlib.util
import json
import subprocess
from pathlib import Path


def read_report(path, returncode, expected_host_pid=None):
    if returncode != 0:
        raise RuntimeError(f'Native sketch inspection failed with exit code {returncode}; inspect native log/report')
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
    if expected_host_pid is not None:
        if not rows or rows[0] != {'record': 'host', 'pid': expected_host_pid}:
            raise ValueError('Native report host does not match bound CATIA')
        rows = rows[1:]
    if not rows or rows[-1].get('record') != 'completion' or rows[-1].get('complete') is not True:
        raise ValueError('Native sketch report is incomplete')
    if any(row.get('record') not in {'sketch', 'offset'} for row in rows[:-1]):
        raise ValueError('Unexpected native record or early completion')
    offsets = [row for row in rows[:-1] if row['record'] == 'offset']
    if type(rows[-1].get('offset_count')) is not int or rows[-1]['offset_count'] != len(offsets):
        raise ValueError('Native offset count mismatch')
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--base-env', type=Path, required=True)
    parser.add_argument('--settings-source', type=Path, required=True)
    parser.add_argument('--catia', type=Path, default=Path('D:/catia/win_b64'))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    source = args.source.resolve(strict=True)
    runtime = args.runtime.resolve(strict=True)
    executable = runtime/'code/bin/AiCadSketchInspect.exe'
    executable.resolve(strict=True)
    if source.suffix.lower() != '.catpart':
        raise ValueError('Expected an explicit CATPart source')
    run = args.run_dir.resolve()
    run.mkdir(parents=True, exist_ok=False)
    host = run/'host'; host.mkdir()
    spec = importlib.util.spec_from_file_location('caa_configure', root/'clients/caa/configure.py')
    configure = importlib.util.module_from_spec(spec); spec.loader.exec_module(configure)
    seed = configure.seed_settings(args.settings_source, host/'settings')
    (host/'settings-seed.json').write_text(json.dumps(seed, ensure_ascii=False, indent=2), encoding='utf-8')
    environment = configure.environment_text(args.base_env.read_text(encoding='utf-8-sig'), {
        'PATH': str(runtime/'code/bin'), 'CATDLLPath': str(runtime/'code/bin'),
        'CATDictionaryPath': str(runtime/'code/dictionary'), 'CATInstallPath': str(runtime)})
    lines = [line for line in environment.splitlines() if not line.startswith('CATUserSettingPath=')]
    lines.append('CATUserSettingPath='+str(host/'settings'))
    (host/'AICADNative.txt').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    report = run/'offsets.jsonl'
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    command = [str(args.catia.resolve()/'code/bin/CATSTART.exe'), '-run',
               f'AiCadSketchInspect "{source}" "{report}"', '-env', 'AICADNative', '-direnv', str(host), '-nowindow']
    evidence = {'source_sha256': before, 'executable_sha256': hashlib.sha256(executable.read_bytes()).hexdigest(),
                'accepted': False, 'command': command}
    try:
        with (run/'native.log').open('wb') as log:
            process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
            evidence['launcher_pid'] = process.pid
            (run/'invocation.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf-8')
            # 等待原调用；观察超时由外层工具处理，不重放或自动终止原生会话。
            evidence['exit_code'] = process.wait()
        evidence['source_unchanged'] = hashlib.sha256(source.read_bytes()).hexdigest() == before
        if not evidence['source_unchanged']:
            raise ValueError('Source hash changed during read-only inspection')
        rows = read_report(report, evidence['exit_code'])
        evidence['accepted'] = True
        evidence['offset_count'] = rows[-1]['offset_count']
        evidence['report_sha256'] = hashlib.sha256(report.read_bytes()).hexdigest()
    except Exception as error:
        evidence['error'] = str(error)
        raise
    finally:
        (run/'invocation.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf-8')
        print(str(run/'invocation.json'), flush=True)


if __name__ == '__main__':
    main()
