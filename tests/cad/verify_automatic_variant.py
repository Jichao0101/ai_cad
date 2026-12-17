"""Standard V5 technical replay. Use explicit archived trials only, never production defaults."""
from pathlib import Path
from uuid import uuid4
import sys,time
from ai_cad.application import Application, save
from ai_cad.steering_wheel import runtime
from ai_cad import input_bindings
from tests.cad.verify_variant_flow import verify_bridge_evidence


def run(pid, fixture, trials, previous=None):
    root = Path(__file__).resolve().parents[2]
    out = root/'runs'/('automatic-'+fixture.name[:11]+'-'+uuid4().hex[:8])
    if previous:
        out=previous.resolve()
    else:
        out.mkdir()
    print(out, flush=True)
    definition=runtime.read(root/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json')
    current=runtime.read(fixture/'empty.json')
    assert set(current)=={'sources','bindings'}
    ids={key:f'source_{i}' for i,key in enumerate(current['sources'])}
    sources={ids[k]:v for k,v in current['sources'].items()}
    bindings={k:dict(v,source=ids[v['source']]) for k,v in current['bindings'].items()}
    surface=bindings['A面']
    base=dict(workflow='armature',binding=dict(pid=pid))
    app=Application(out/'service',{'armature':definition})
    try:
        inputs=runtime.read(out/'automatic.json') if previous else app.input_catalog(dict(**base,files=[s['path'] for s in sources.values()],
            design_inputs=dict(sources=sources,bindings=bindings),automatic=True,
            surface=dict(surface,sha256=sources[surface['source']]['sha256'])))['resolved_inputs']
        if not previous: save(out/'automatic.json',inputs)
        print(inputs['selection_review'],flush=True)
        request=dict(**base,command='start',parameters={},design_inputs=inputs,output_directory=str(out))
        if previous:
            old=runtime.read(out/'latest.json')
            s=old['state']
            assert s['status']=='waiting_parameter' and all(runtime.read(f)['phase']=='returned' for f in (out/'service').glob('*/receipt.json'))
            key=s['pending_parameter']['parameter']
            request=dict(command='resume',task_id=old['task_id'],expected_revision=s['revision'],
                         parameter_changes={key:trials[key]})
        for _ in range(40):
            rid=uuid4().hex
            app.submit(dict(request,request_id=rid),trial_basis={} if request['command']=='start' else None)
            while (receipt:=app.receipt(rid))['phase'] in ('accepted','running'):
                time.sleep(1)
            save(out/(rid+'.json'),receipt)
            if receipt['phase']!='returned':
                raise RuntimeError(str(receipt.get('error',receipt['phase'])))
            snap=app.review(receipt['task_id'])
            save(out/'latest.json',snap)
            s=snap['state']
            print(s['status'],s['revision'],len(s['completed']),s.get('failed_step'),s.get('error'),flush=True)
            if any(r.get('status') in ('write_failed','display_failed') for r in snap['reports']):
                raise RuntimeError('Report failed')
            request=dict(task_id=receipt['task_id'],expected_revision=s['revision'])
            if s['status']=='waiting_parameter':
                key=s['pending_parameter']['parameter']
                print('technical replay',key,flush=True)
                request.update(command='resume',parameter_changes={key:trials[key]})
            elif s['status']=='waiting_confirmation':
                pending=s['pending_confirmation']
                if s['completed'][-1]=='rim_finish':
                    save(out/'bridge.json',verify_bridge_evidence(snap))
                request.update(command='confirm',fingerprint=pending['fingerprint'],confirmed_by='user-authorized-automatic-technical-confirmation')
                if pending.get('width_change'): request.update(width_change=pending['width_change'])
            elif s['status']=='completed':
                input_bindings.verify(s['flow']['input_snapshot'])
                assert len(s['completed'])==23 and len(s['confirmations'])==4
                assert all(s['flow']['input_snapshot'][k]==v for k,v in inputs.items())
                verify_bridge_evidence(snap,runtime.read(out/'bridge.json'))
                for record in s['outputs'].values():
                    path=Path(snap['runtime_root'])/s['run_id']/record['file']
                    assert runtime.digest(path)==record['sha256']
                save(out/'verified.json',dict(task=receipt['task_id'],run=s['run_id'],technical_only=True))
                return
            else:
                raise RuntimeError(s['status'])
        raise RuntimeError('Command limit')
    finally:
        app.close()


if __name__=='__main__':
    reference=runtime.read(Path(sys.argv[3]))
    centers=runtime.read(Path(__file__).resolve().parents[2]/'migration/g3-derived-centers.json')['trials']
    run(int(sys.argv[1]),Path(sys.argv[2]),{**reference['parameters'],**reference['embedded_trials'],**centers},
        Path(sys.argv[4]) if len(sys.argv)>4 else None)
