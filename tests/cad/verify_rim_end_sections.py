"""验证真实端面/边界；输入为已打开保存、6点宽14mm的三段Rib模型。"""
import argparse,json,hashlib
from pathlib import Path
from ai_cad import cad_session
from ai_cad.steering_wheel import rim_end_sections


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    app=cad_session.connect();assert len(cad_session.application_processes(app.FullName))==1
    d=app.ActiveDocument;source=Path(d.FullName);assert source.resolve()==args.input.resolve() and d.Saved
    profile=d.Part.HybridBodies.Item('B30_Section6').HybridSketches.Item('Section6Offsets')
    assert abs(profile.Constraints.Item('偏移.100').Dimension.Value-14)<1e-6
    before=hashlib.sha256(source.read_bytes()).hexdigest()
    folder=args.output.resolve();folder.mkdir(parents=True,exist_ok=False)
    d.SaveAs(str(folder/'EndSections14.CATPart'))
    report={'source':str(source),'source_sha256':before,'passed':False}
    try:
     report['initial']=rim_end_sections.create(d);d.Save();d.Close();d=app.Documents.Open(str(folder/'EndSections14.CATPart'))
     report['reopened']=rim_end_sections.measure(d)
     for key,r in report['initial'].items():
      for metric in ['area_mm2','perimeter_mm']:assert abs(report['reopened'][key][metric]-r[metric])<1e-6
     assert hashlib.sha256(source.read_bytes()).hexdigest()==before
     profile=d.Part.HybridBodies.Item('B30_Section6').HybridSketches.Item('Section6Offsets')
     assert abs(profile.Constraints.Item('偏移.100').Dimension.Value-14)<1e-6
     profile.Constraints.Item('偏移.100').Dimension.Value=13
     d.Part.Update();report['updated']=rim_end_sections.measure(d)
     for key in report['initial']:
      if key!='Rim6_start':assert report['updated'][key]==report['reopened'][key]
     assert abs(report['initial']['Rim6_start']['area_mm2']-report['updated']['Rim6_start']['area_mm2']-3.3)<1e-6
     changed=folder/'EndSections13.CATPart';d.SaveAs(str(changed));d.Close();d=app.Documents.Open(str(changed))
     report['updated_reopened']=rim_end_sections.measure(d)
     for key in report['updated']:
      for metric in ['area_mm2','perimeter_mm','closure_error_mm']:
       assert abs(report['updated_reopened'][key][metric]-report['updated'][key][metric])<1e-6
     report['passed']=True
    finally:
     (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
     print(str(folder/'result.json'))


if __name__ == '__main__':
    main()
