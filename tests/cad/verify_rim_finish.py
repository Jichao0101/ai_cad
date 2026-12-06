"""对已打开的14mm桥接模型验证关联裁剪/镜像、改参和保存重开。"""
import argparse,json
from pathlib import Path
from ai_cad import cad_session
from ai_cad.steering_wheel import rim_finish


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    app=cad_session.connect();assert len(cad_session.application_processes(app.FullName))==1
    d=app.ActiveDocument;assert Path(d.FullName).resolve()==args.input.resolve() and d.Saved
    profile=d.Part.HybridBodies.Item('B30_Section6').HybridSketches.Item('Section6Offsets')
    assert abs(profile.Constraints.Item('偏移.100').Dimension.Value-14)<1e-6
    folder=args.output.resolve();folder.mkdir(parents=True,exist_ok=False);d.SaveAs(str(folder/'Rim14.CATPart'));r={'passed':False}
    try:
     r['initial']=rim_finish.create(d);d.Save();d.Close();d=app.Documents.Open(str(folder/'Rim14.CATPart'));r['reopened']=rim_finish.measure(d)
     for k in ['volume_mm3','area_mm2','cog_y_mm']:assert abs(r['initial'][k]-r['reopened'][k])<1e-6
     profile=d.Part.HybridBodies.Item('B30_Section6').HybridSketches.Item('Section6Offsets')
     profile.Constraints.Item('偏移.100').Dimension.Value=13.;d.Part.Update();r['updated']=rim_finish.measure(d)
     assert r['updated']['volume_mm3']<r['initial']['volume_mm3']
     d.SaveAs(str(folder/'Rim13.CATPart'));d.Close();d=app.Documents.Open(str(folder/'Rim13.CATPart'));r['updated_reopened']=rim_finish.measure(d)
     for k in ['volume_mm3','area_mm2','half_volume_mm3']:assert abs(r['updated'][k]-r['updated_reopened'][k])<1e-6
     r['passed']=True;app.ActiveWindow.ActiveViewer.Reframe()
    except Exception as e:r['error']=str(e);raise
    finally:
     (folder/'result.json').write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf-8');print(r,flush=True)


if __name__ == '__main__':
    main()
