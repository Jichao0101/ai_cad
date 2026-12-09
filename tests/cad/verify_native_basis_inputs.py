"""真实设计输入→原生基准链；不继承阶段轮圈、原点或对称面。

本用例供显式CAD集成验证；不经过模型，不改变业务检查阈值。
暂存模式保留未保存文档及报告，不能记为运行时/保存重开验收。
"""
import argparse
import hashlib
import json
import math
from datetime import datetime
from pathlib import Path

from ai_cad import cad_session
from ai_cad.steering_wheel import design_inputs, native_symmetry, native_datum


def main():
    import win32com.client
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--in-memory',action='store_true')
    args=parser.parse_args()
    manifest=json.loads(args.manifest.read_text(encoding='utf-8'))
    source=Path(manifest['source']).resolve(strict=True)
    source_hash=hashlib.sha256(source.read_bytes()).hexdigest()
    if source_hash!=manifest['sha256']:raise ValueError('Source version differs from manifest')
    app=win32com.client.GetActiveObject('CATIA.Application')
    if len(cad_session.application_processes(app.FullName))!=1:raise ValueError('Exactly one CATIA host required')
    root=Path(__file__).resolve().parents[2]
    folder=root/'runs'/datetime.now().strftime('native-basis-inputs-%Y%m%d-%H%M%S')
    folder.mkdir(parents=True)
    report={'source':str(source),'source_sha256':source_hash,'ds_status':'not_evaluated',
            'scope':'six embedded design inputs only; no inherited stage construction'}
    original=app.Documents.Open(str(source))
    doc=None
    alerts=app.DisplayFileAlerts
    app.DisplayFileAlerts=False
    try:
        basis=original.Part.HybridBodies.Item('工作界面').HybridBodies.Item('1.建立基准坐标系')
        old_origin=basis.HybridShapes.Item('相交线与A面底部的交点（坐标原点）')
        expected_origin=native_datum._unique_point(original,old_origin)
        old_normal=basis.HybridShapes.Item('A面9点钟的极值点到对称面的法线（长度不定）')
        expected_seed=native_datum._values(original.GetWorkbench('SPAWorkbench').GetMeasurable(old_normal.Point),'GetPoint',3)
        limits=[old_normal.BeginOffset.Value,old_normal.EndOffset.Value]
        allow_non_coplanar=not basis.HybridShapes.Item('法线与管柱轴线所形成的平面2').ForbidNonCoplanarLines
        old_offset=basis.HybridShapes.Item('对称面沿9点方向偏置300mm所形成的偏置面1')
        offset_mm=old_offset.OffsetValue.Value
        # 以原件的正方向作技术复现；不自行定义业务轴向标准。
        column_direction=manifest['column_direction']
        doc=app.Documents.Add('Part')
        report['document']=doc.Name
        report['inputs']=design_inputs.create({'source':original},doc,{name:{'source':'source','object_path':path} for name,path in manifest['objects'].items()}, {name: ('surface' if name == 'A面' else 'curve' if name == '管柱轴线' else 'point') for name in manifest['objects']})
        objects=report['inputs']['objects']
        assert report['inputs']['imported_count']==6
        assert doc.Part.HybridBodies.Count==1 and doc.Part.AxisSystems.Count==0
        pairs=[[objects[name] for name in pair] for pair in manifest['point_pairs']]
        report['symmetry']=native_symmetry.create(doc,pairs,objects[manifest['roles']['column']],[0,1,0])
        symmetry_path=[{'collection':'HybridBodies','name':native_symmetry.CONTAINER},
                       {'collection':'HybridShapes','name':'SymmetryPlane'}]
        # 实测对照先确定偏置侧；不猜测新建平面的内部参数方向。
        distance_parameters={'plane_path':symmetry_path,'surface_path':objects[manifest['roles']['surface']],
                             'offset_mm':offset_mm,'reverse_offset':True,'extremum_type':1}
        report['distance']=native_datum.create_reference_distance(doc,distance_parameters)
        if math.dist(report['distance']['surface_point_mm'],expected_seed)>1e-5:
            raise ValueError('Generated extremum differs from source seed; inspect offset/axis sense before continuing')
        parameters={'symmetry_path':symmetry_path,'column_path':objects[manifest['roles']['column']],
            'seed_path':[{'collection':'HybridBodies','name':'B10_ReferenceDistance'},
                         {'collection':'HybridShapes','name':'ClosestSurfacePoint'}],
            'bottom_path':objects[manifest['roles']['surface']], 'line_limits_mm':limits,
            'allow_non_coplanar':allow_non_coplanar,'positive_y':[0,1,0],'positive_z':column_direction}
        report['datum']=native_datum.create(doc,parameters)
        report['origin_difference_mm']=math.dist(report['datum']['origin_mm'],expected_origin)
        if report['origin_difference_mm']>1e-5:raise ValueError('Origin differs from the clarified source construction')
        report['parameters']={'datum':parameters,'distance':distance_parameters}
        report['counts']={'hybrid_bodies':doc.Part.HybridBodies.Count,'axis_systems':doc.Part.AxisSystems.Count,
                           'solid_shapes':doc.Part.MainBody.Shapes.Count}
        assert report['counts']=={'hybrid_bodies':4,'axis_systems':1,'solid_shapes':0}
        report['creation_passed']=True
        if not args.in_memory:
            output=folder/'Basis.CATPart'
            doc.SaveAs(str(output))
            doc.Close()
            doc=app.Documents.Open(str(output))
            reopened=native_datum.measure(doc,parameters)
            assert math.dist(reopened['origin_mm'],report['datum']['origin_mm'])<1e-6
            report['reopened']=reopened
            report['output_sha256']=hashlib.sha256(output.read_bytes()).hexdigest()
        report['save_reopen']='pending' if args.in_memory else 'passed'
    except Exception as error:
        report['error']=str(error)
        raise
    finally:
        original.Close()
        app.DisplayFileAlerts=alerts
        report['source_unchanged']=hashlib.sha256(source.read_bytes()).hexdigest()==source_hash
        (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(str(folder/'result.json'),flush=True)
        # 无论技术失败还是保存失败，工作文档保留供检查；源件从不保存。
        if doc is not None:doc.Activate()


if __name__=='__main__':main()
