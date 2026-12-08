"""迁移后的冻结包离线验收：不调用模型、不连接CATIA、不修改业务文件。"""
import argparse
import json
import locale
import os
from pathlib import Path
import subprocess
import tempfile
import time


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package',type=Path,required=True)
    parser.add_argument('--report',type=Path,required=True)
    args=parser.parse_args()
    package=args.package.resolve(strict=True)
    executable=package/'ai-cad.exe'
    env={key:value for key,value in os.environ.items()
         if key.upper() not in {'PYTHONPATH','PYTHONHOME','VIRTUAL_ENV','PATH'}}
    env['PATH']=str(Path(os.environ['SystemRoot'])/'System32')
    with tempfile.TemporaryDirectory(prefix='AI CAD 独立启动 ') as temporary:
        cwd=Path(temporary)
        def run(*arguments):
            return subprocess.run([str(executable),*arguments],cwd=cwd,env=env,
                                  capture_output=True,encoding=locale.getencoding(),check=True,timeout=40)
        report={'package':str(package),'scope':'frozen_startup_and_http_only',
                'check':json.loads(run('check').stdout),'commands':[]}
        for command in ('setup','service','panel','model','cli','configure'):
            result=run(command,'--help')
            if 'usage:' not in result.stdout:
                raise AssertionError('Missing command help: '+command)
            report['commands'].append(command)
        workspace=cwd/'运行数据'
        log=cwd/'service.log'
        with log.open('wb') as stream:
            process=subprocess.Popen([str(executable),'service','--config',
                str(package/'config/workflows.json'),'--workspace',str(workspace)],
                cwd=cwd,env=env,stdout=stream,stderr=subprocess.STDOUT)
            try:
                connection=workspace/'connection.json'
                deadline=time.monotonic()+30
                while not connection.exists():
                    if process.poll() is not None or time.monotonic()>deadline:
                        raise RuntimeError('Frozen service failed: '+log.read_text(encoding=locale.getencoding()))
                    time.sleep(0.1)
                result=json.loads(run('cli','--connection',str(connection),'capabilities').stdout)
                report['capabilities']=result
                report['cad_operations_executed']=False
                report['shutdown']=json.loads(run('cli','--connection',str(connection),'shutdown').stdout)
                process.wait(timeout=10)
            finally:
                if process.poll() is None:
                    # 仅清理本脚本启动的空闲测试进程，不用于真实CAD任务。
                    process.terminate()
                    process.wait(timeout=10)
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(str(args.report))


if __name__=='__main__':
    main()
