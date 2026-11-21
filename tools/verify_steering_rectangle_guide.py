"""验证原生曲线上的矩形截面方向、派生半厚及失败后恢复。"""
import copy,json,sys
from pathlib import Path
from datetime import datetime
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from projects.steering_wheel import runtime


def main():
    import pythoncom,win32com.client
    root=Path(__file__).resolve().parents[1]
    output=root/'runs'/datetime.now().strftime('steering-rectangle-guide-%Y%m%d-%H%M%S-%f');output.mkdir(parents=True)
    app=win32com.client.GetActiveObject('CATIA.Application');doc=app.Documents.Add('Part')
    part=doc.Part;factory=part.HybridShapeFactory;support=part.HybridBodies.Add();support.Name='Guides'
    points=[]
    for coordinates in [(10.,20.,30.),(40.,60.,30.),(22.,40.,34.)]:
        point=factory.AddNewPointCoord(*coordinates);support.AppendHybridShape(point);points.append(point)
    line=factory.AddNewLinePtPt(part.CreateReferenceFromObject(points[0]),part.CreateReferenceFromObject(points[1]))
    line.Name='Line';support.AppendHybridShape(line)
    spline=factory.AddNewSpline()
    for i in [0,2,1]:spline.AddPoint(part.CreateReferenceFromObject(points[i]))
    spline.Name='Spline';support.AppendHybridShape(spline)
    extra=[]
    for coordinates in [(52.,76.,30.),(82.,116.,30.)]:
        point=factory.AddNewPointCoord(*coordinates);support.AppendHybridShape(point);extra.append(point)
    second=factory.AddNewLinePtPt(*[part.CreateReferenceFromObject(point) for point in extra])
    second.Name='Second';support.AppendHybridShape(second);part.Update()
    source=output/'Guides.CATPart';doc.SaveAs(str(source));doc.Close()
    objects={name:[{'collection':'HybridBodies','name':'Guides'},{'collection':'HybridShapes','name':name}] for name in ['Line','Spline','Second']}
    definition={'parameters':{'thickness_mm':{'default':8.4,'min':8,'max':12}},'max_attempts':3,'fixture_only':True,
        'external_objects':{'cas':{'path':str(source),'sha256':runtime.digest(source),'unit':'mm','coordinate_system':'design_global','objects':objects}},
        'steps':[{'id':'rim','operation':'native_guide','inputs':{'source':'cas'},'output':'rim_part',
                  'parameters':{'guide_binding':'Line','rectangle':{'width_mm':12,'thickness_mm':{'parameter':'thickness_mm'},'thickness_direction':[0,0,1],'end_thickness_direction':[0,0,1]}},
                  'check':{'measurement':'volume_mm3','minimum':5500,'source':'fixture only, not DS'}}]}
    folder,state=runtime.start(definition,{},output)
    assert state['status']=='check_failed',state.get('error')
    initial=state['outputs']['rim_part']['measurements'];retained=state['outputs']['cas'].copy()
    assert abs(initial['volume_mm3']-5040)<1e-5
    assert initial['half_thickness_mm']==4.2
    state=runtime.resume(folder,state['revision'],{'thickness_mm':10})
    assert state['status']=='completed',state.get('error')
    result=state['outputs']['rim_part']['measurements']
    assert abs(result['volume_mm3']-6000)<1e-5 and result['half_thickness_mm']==5
    assert result['section_frame'][6:]==[0,0,1]
    assert state['outputs']['cas']==retained
    _,clean=runtime.start(definition,{'thickness_mm':10},output)
    assert clean['status']=='completed',clean.get('error')
    assert abs(clean['outputs']['rim_part']['measurements']['volume_mm3']-result['volume_mm3'])<1e-6
    doc=app.Documents.Open(str(folder/state['outputs']['rim_part']['file']))
    part=doc.Part;spa=doc.GetWorkbench('SPAWorkbench');z=[]
    for i in range(4):
        point=part.FindObjectByName('B30_Section_Corner_'+str(i))
        measured=spa.GetMeasurable(part.CreateReferenceFromObject(point))
        values=win32com.client.VARIANT(pythoncom.VT_BYREF|pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,[0.0]*3)
        measured._oleobj_.Invoke(measured._oleobj_.GetIDsOfNames('GetPoint'),0,1,0,values)
        z.append(values.value[2])
    assert min(z)==25 and max(z)==35
    reopened=spa.GetMeasurable(part.CreateReferenceFromObject(part.MainBody)).Volume*1e9
    assert abs(reopened-6000)<1e-5
    doc.Close()
    bad=copy.deepcopy(definition);bad['steps'][0]['parameters']['rectangle']['thickness_direction']=[.6,.8,0]
    _,bad_state=runtime.start(bad,{},output)
    assert bad_state['status']=='execution_error' and 'parallel' in bad_state['error']
    curved=copy.deepcopy(definition);curved['steps'][0]['parameters']['guide_binding']='Spline';curved['steps'][0].pop('check')
    _,curved_state=runtime.start(curved,{},output)
    assert curved_state['status']=='completed',curved_state.get('error')
    assert result['end_sections']['section_kind']=='rectangle'
    assert result['end_sections']['sections']['end']['y']==[0,0,1]
    curved_ends=curved_state['outputs']['rim_part']['measurements']['end_sections']['sections']
    assert sum((a-b)**2 for a,b in zip(curved_ends['start']['y'],curved_ends['end']['y']))>1e-4
    ambiguous=copy.deepcopy(definition)
    ambiguous['steps'][0]['parameters']['rectangle']['end_thickness_direction']=[-.8,.6,1]
    _,ambiguous_state=runtime.start(ambiguous,{'thickness_mm':12},output)
    assert ambiguous_state['status']=='execution_error' and 'uniquely orient' in ambiguous_state['error']
    bridge_flow=copy.deepcopy(definition);bridge_flow['steps'][0].pop('check')
    datum=runtime.read(root/'tests/fixtures/steering_baffle_flow.json')['steps'][0]
    bridge_flow['steps'].insert(0,datum)
    other=copy.deepcopy(bridge_flow['steps'][1]);other.update(id='second',output='second_part')
    other['parameters']['guide_binding']='Second';other['parameters']['rectangle']['thickness_mm']=8.4
    bridge_flow['steps'].extend([other,
        {'id':'bridge','operation':'rim_bridge','inputs':{'basis':'basis','first':'rim_part','second':'second_part'},
         'output':'bridge_part','parameters':{'endpoints':{'first':'end','second':'start'}},
         'checks':[{'id':'bridge-fixture-volume','measurement':'volume_mm3','minimum':2200,'maximum':2300,'unit':'mm3','source':'mechanism fixture, not DS','version':'1'}]},
        {'id':'union','operation':'combine','inputs':{'first':'rim_part','bridge':'bridge_part','second':'second_part'},'output':'joined_part','parameters':{}},
        {'id':'domains','operation':'solid_domains','inputs':{'source':'joined_part'},'output':'step_evidence','parameters':{},
         'checks':[{'id':'one-solid','measurement':'step_solid_count','minimum':1,'maximum':1,'unit':'count','source':'STEP fixture, not DS','version':'1'}]}])
    bridge_folder,bridge_state=runtime.start(bridge_flow,{},output)
    assert bridge_state['status']=='check_failed' and bridge_state['check']['step']=='bridge',bridge_state.get('error')
    unchanged={key:bridge_state['outputs'][key] for key in ['basis','cas','second_part']}
    bridge_state=runtime.resume(bridge_folder,bridge_state['revision'],{'thickness_mm':10})
    assert bridge_state['status']=='completed',bridge_state.get('error')
    assert bridge_state['recovery']['execute']==['rim','bridge','union','domains']
    assert all(bridge_state['outputs'][key]==record and runtime.digest(bridge_folder/record['file'])==record['sha256'] for key,record in unchanged.items())
    assert abs(bridge_state['outputs']['bridge_part']['measurements']['volume_mm3']-2208)<1e-6
    _,clean_bridge=runtime.start(bridge_flow,{'thickness_mm':10},output)
    assert clean_bridge['status']=='completed',clean_bridge.get('error')
    assert abs(clean_bridge['outputs']['joined_part']['measurements']['volume_mm3']-bridge_state['outputs']['joined_part']['measurements']['volume_mm3'])<1e-6
    doc=app.Documents.Open(str(bridge_folder/bridge_state['outputs']['bridge_part']['file']))
    try:
        assert doc.Part.MainBody.Shapes.Item('B45_Bridge').Name=='B45_Bridge'
        reopened_bridge=doc.GetWorkbench('SPAWorkbench').GetMeasurable(doc.Part.CreateReferenceFromObject(doc.Part.MainBody)).Volume*1e9
        assert abs(reopened_bridge-bridge_state['outputs']['bridge_part']['measurements']['volume_mm3'])<1e-6
    finally:doc.Close()
    assert runtime.digest(source)==definition['external_objects']['cas']['sha256']
    report={'fixture_only':True,'passed':True,'initial':initial,'updated':result,'corner_z_mm':z,
            'spline':curved_state['outputs']['rim_part']['measurements'],'parallel_direction_rejected':True,
            'ambiguous_square_end_rejected':True,'rectangle_bridge_run':str(bridge_folder),'rectangle_bridge_recovery':bridge_state['recovery'],
            'bridge_volume_mm3':bridge_state['outputs']['bridge_part']['measurements']['volume_mm3'],'reopened_bridge_volume_mm3':reopened_bridge,
            'bridge_step_solid_count':bridge_state['outputs']['step_evidence']['measurements']['step_solid_count'],
            'reopened_volume_mm3':reopened,'source_unchanged':True,'clean_build_matches':True,'run_directory':str(folder)}
    (output/'result.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report),flush=True)


if __name__=='__main__':main()
