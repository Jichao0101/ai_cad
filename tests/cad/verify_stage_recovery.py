from pathlib import Path
import time, threading, secrets, json
from unittest.mock import patch
from ai_cad.application import Application,save
from ai_cad.server import create_server,_service_instance
from ai_cad.steering_wheel import runtime,cad_execution
from clients.plugin_panel import TaskClient, recovery_action, call
from datetime import datetime
import argparse
parser=argparse.ArgumentParser(description='标准 V5 保存后模拟回执失败，验证同运行核对和重试')
parser.add_argument('--pid',type=int,required=True)
parser.add_argument('--input-request',type=Path,required=True)
args=parser.parse_args()
root=Path('runs')/datetime.now().strftime('recovery-v5-%Y%m%d-%H%M%S')
root=root.resolve()
root.mkdir()
print(root,flush=True)
inputs=runtime.read(args.input_request)['design_inputs']
flow=runtime.read('src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json')
original=cad_execution.save_document
def fault(*args,**kwargs):
    original(*args,**kwargs)
    raise RuntimeError('Injected failure after verified SaveAs')
def current():
    while True:
        result=client.refresh()
        if client.record['pending']:
            if result['receipt']['phase']=='interrupted_unknown':raise RuntimeError('interrupted')
            time.sleep(.4)
            continue
        if not result.get('state'):raise RuntimeError(result['receipt'].get('error'))
        state=result['state']
        reports=call(client.connection,'GET','/reports/'+client.record['task_id'])
        action=recovery_action(state,reports)
        print(state['revision'],state['status'],action,flush=True)
        return state,action,result
with _service_instance():
    app=Application(root/'service',{'armature':flow})
    token=secrets.token_hex(32)
    server=create_server(app,token)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    client=TaskClient({'url':'http://127.0.0.1:'+str(server.server_port),'token':token},{'pid':args.pid},root/'journal.json')
    try:
        with patch.object(cad_execution,'save_document',side_effect=fault):
            client.submit('start',workflow='armature',parameters={},design_inputs=inputs)
            first,action,snapshot=current()
        assert action=='reconcile' and first['error']=='Injected failure after verified SaveAs',first.get('error')
        folder=Path(snapshot['runtime_root'])/first['run_id']
        candidate=folder/first['executions'][-1]['saves'][-1]['file']
        before=runtime.digest(candidate)
        client.submit(action,expected_revision=first['revision'])
        second,action,_=current()
        assert action=='retry' and second['outputs']==first['outputs'] and first['attempts']==second['attempts'] and len(second['executions'])==1
        client.submit(action,expected_revision=second['revision'])
        final,action,receipt=current()
        assert final['status']=='waiting_confirmation' and final['completed']==['design_inputs','symmetry','reference_distance','origin']
        assert final['run_id']==first['run_id'] and len(final['attempts'])==2 and runtime.digest(candidate)==before
        assert final['executions'][1]['file']!=candidate.name and receipt['receipt']['presentation']['up_to_date']
        assert all(runtime.digest(Path(x['path']))==x['sha256'] for x in inputs['sources'].values())
        save(root/'result.json',dict(passed=True,scope='Real standard V5 SaveAs with simulated lost downstream reply, HTTP and TaskClient, no GUI click',task=client.record['task_id'],folder=str(folder),revisions=[x['revision'] for x in [first,second,final]],candidate=candidate.name,sha256=before,new_file=final['executions'][1]['file'],completed=final['completed'],presentation=receipt['receipt']['presentation']))
    finally:
        server.shutdown()
        server.server_close()
        app.close()
