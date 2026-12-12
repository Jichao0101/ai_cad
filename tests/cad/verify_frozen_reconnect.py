"""已解压交付包的真实 V5 服务重连测试。保持宿主不变，仅技术确认。"""
import argparse
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path
from uuid import uuid4

from clients.cli import call
from clients.plugin_panel import TaskClient, journal_identity


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def verify(args):
    package = args.package.resolve(strict=True)
    work = Path(__file__).resolve().parents[2]/'runs'/('frozen-reconnect-'+uuid4().hex)
    work.mkdir()
    print(work,flush=True)
    binding = {'pid':args.pid}
    request = read(args.input_request)['design_inputs']
    report = {'scope':'Frozen service and TaskClient on existing standard V5; no installation or native click',
              'package':str(package),'passed':False,'stages':[]}
    service = None
    connection = None

    def start():
        nonlocal service, connection
        session = work/uuid4().hex
        session.mkdir()
        env = {k:v for k,v in os.environ.items() if k.upper() not in ('PYTHONPATH','PYTHONHOME','VIRTUAL_ENV','PATH')}
        env['PATH'] = str(Path(os.environ['SystemRoot'])/'System32')
        with (session/'service.log').open('wb') as log:
            service = subprocess.Popen([str(package/'ai-cad.exe'),'service','--config',str(package/'config/workflows.json'),
                '--workspace',str(session),'--task-root',str(work/'任务回执')],cwd=session,env=env,
                stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
        deadline=time.monotonic()+45
        while not (session/'connection.json').exists():
            if service.poll() is not None or time.monotonic()>deadline:
                raise RuntimeError('Frozen service unavailable: '+str(session/'service.log'))
            time.sleep(.2)
        connection=read(session/'connection.json')
        assert 'reference_generated_armature' in call(connection,'GET','/capabilities')
        return TaskClient(connection,binding,work/'panel'/(journal_identity(binding,connection)+'.json'))

    def stop():
        if service and service.poll() is None and connection:
            call(connection,'POST','/shutdown',{})
            service.wait(timeout=20)

    try:
        client=start()
        client.submit('start',workflow='reference_generated_armature',design_inputs=request,parameters={})
        deadline=time.monotonic()+1200
        while True:
            snapshot=client.refresh()
            if snapshot['receipt']['phase']=='interrupted_unknown':
                raise RuntimeError('Unknown execution state; do not replay')
            if client.record.get('pending'):
                if time.monotonic()>deadline:
                    raise TimeoutError('No replay; inspect active task')
                time.sleep(1)
                continue
            state=snapshot['state']
            gate=state.get('pending_confirmation',{}).get('step')
            report['task_id']=snapshot['task_id']
            report['stages'].append([state['revision'],state['status'],gate])
            print(report['stages'][-1],flush=True)
            (work/'result.json').write_text(json.dumps(report,indent=2),encoding='utf8')
            if gate=='origin':
                before=connection
                stop()
                connection=None
                client=start()
                assert before['token']!=connection['token']
                restored=client.refresh()
                assert restored['task_id']==snapshot['task_id'] and restored['state']==state
                report['reconnected']=True
            if state['status']=='waiting_confirmation':
                client.confirm('user-authorized-automatic-technical-confirmation')
            elif state['status']=='completed':
                assert report['reconnected'] and len(state['completed'])==23
                assert [s[2] for s in report['stages']]==['origin','rim_finish','baffle_assembly','switch_clearance',None]
                reports=call(connection,'GET','/reports/'+snapshot['task_id'])
                engineering=next(item for item in reports if item.get('kind')=='engineering_checks')
                assert engineering['rule_counts']['passed']==6 and engineering['ds_status']=='not_evaluated'
                report['rule_counts']=engineering['rule_counts']
                report['presentation']=snapshot['receipt']['presentation']
                assert report['presentation']['up_to_date']
                model=Path(report['presentation']['file'])
                assert hashlib.sha256(model.read_bytes()).hexdigest()==state['outputs'][state['flow']['steps'][-2]['output']]['sha256']
                report['passed']=True
                return
            else:
                raise RuntimeError('Inspect original receipt and state: '+str(state.get('failed_step')))
    finally:
        (work/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
        stop()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package',type=Path,required=True)
    parser.add_argument('--input-request',type=Path,required=True)
    parser.add_argument('--pid',type=int,required=True)
    parser.add_argument('--auto-confirm-technical',action='store_true',required=True)
    verify(parser.parse_args())
