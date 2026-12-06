"""从已打开的13mm端面产物构造两桥接，并验证改参和保存重开。"""
import argparse,json,hashlib,math
from pathlib import Path
from ai_cad import cad_session
from ai_cad.steering_wheel import reference_rim_bridges as rb


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    app=cad_session.connect();assert len(cad_session.application_processes(app.FullName))==1
    d=app.ActiveDocument;source=args.input.resolve();assert Path(d.FullName).resolve()==source and d.Saved
    profile=d.Part.HybridBodies.Item('B30_Section6').HybridSketches.Item('Section6Offsets')
    assert abs(profile.Constraints.Item('偏移.100').Dimension.Value-13.0)<1e-6
    digest=hashlib.sha256(source.read_bytes()).hexdigest();folder=args.output.resolve();folder.mkdir(parents=True,exist_ok=False)
    default=folder/'Bridges13.CATPart';d.SaveAs(str(default));r={'source':str(source),'source_sha256':digest,'passed':False}
    def compare(a,b):
     if isinstance(b,dict):
      for k,v in b.items():compare(a[k],v)
     elif isinstance(b,list):
      assert len(a)==len(b)
      for x,y in zip(a,b):compare(x,y)
     elif isinstance(b,(int,float)):assert abs(a-b)<1e-6
     else:assert a==b
    try:
     r['initial']=rb.create(d);d.Save();d.Close();d=app.Documents.Open(str(default));r['reopened_initial']=rb.measure(d);compare(r['reopened_initial'],r['initial'])
     sketch=d.Part.HybridBodies.Item('B30_Section6').HybridSketches.Item('Section6Offsets');sketch.Constraints.Item('偏移.100').Dimension.Value=14.0;d.Part.Update();r['updated']=rb.measure(d)
     assert r['updated']['volume_mm3']>r['initial']['volume_mm3']
     for name in ['Rim12_end','Rim9_start','Rim9_end']:compare(r['updated']['closing_points'][name],r['initial']['closing_points'][name])
     assert math.dist(r['updated']['closing_points']['Rim6_start']['coordinates_mm'],r['initial']['closing_points']['Rim6_start']['coordinates_mm'])>.1
     changed=folder/'Bridges14.CATPart';d.SaveAs(str(changed));d.Close();d=app.Documents.Open(str(changed));r['reopened_updated']=rb.measure(d);compare(r['reopened_updated'],r['updated']);assert hashlib.sha256(source.read_bytes()).hexdigest()==digest;r['passed']=True;app.ActiveWindow.ActiveViewer.Reframe()
    except Exception as e:r['error']=str(e);raise
    finally:
     (folder/'result.json').write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf-8');print({'passed':r['passed'],'error':r.get('error'),'initial_volume':r.get('initial',{}).get('volume_mm3'),'updated_volume':r.get('updated',{}).get('volume_mm3')},flush=True)


if __name__ == '__main__':
    main()
