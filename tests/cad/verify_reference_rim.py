"""从已完成的十二步HTTP默认产物验证三段Rib、宽度更新及保存重开。"""
import argparse
import hashlib
import json
import shutil
from pathlib import Path

from ai_cad import cad_session
from ai_cad.steering_wheel import reference_rim, section_pair_profiles, runtime


def compare_readback(actual, expected):
    assert actual['segments'] == expected['segments']
    assert actual['up_to_date'] == expected['up_to_date']
    # SPA重算浮点末位可变；此容差只核对持久化读回，不是业务验收阈值。
    for key in ('volume_mm3', 'area_mm2'):
        assert abs(actual[key]-expected[key]) <= 1e-6, key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task-directory', required=True, type=Path)
    parser.add_argument('--initial-report', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    state = json.loads(args.initial_report.read_text(encoding='utf-8'))['state']
    assert state['status'] == 'completed'
    record = state['outputs']['section6_profile_part']
    source = (args.task_directory/'runtime'/state['run_id']/record['file']).resolve()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == record['sha256']
    definition = runtime.read(Path(reference_rim.__file__).parent/'workflows/reference_rim_guides_flow.json')
    step = next(s for s in definition['steps'] if s['operation']=='reference_rim')
    inputs = runtime._stage_inputs(source.parent, state, step)
    folder = args.output.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    target = folder/'RimSegments13.CATPart'
    app = cad_session.connect()
    assert len(cad_session.application_processes(app.FullName)) == 1
    # 同一任务的快照共享内部身份，先关闭该任务已保存的展示文档。
    for index in range(app.Documents.Count, 0, -1):
        opened = app.Documents.Item(index)
        if Path(opened.FullName).resolve().parent == source.parent:
            assert opened.Saved
            opened.Close()
    shutil.copy2(source, target)
    report = {'source': str(source), 'source_sha256': record['sha256'], 'passed': False}
    doc = app.Documents.Open(str(target))
    try:
        report['initial'] = reference_rim.create(doc, inputs)
        doc.Save()
        doc.Close()
        doc = app.Documents.Open(str(target))
        report['reopened_initial'] = reference_rim.measure(doc)
        compare_readback(report['reopened_initial'], report['initial'])
        profile = doc.Part.HybridBodies.Item('B30_Section6').HybridSketches.Item('Section6Offsets')
        profile.Constraints.Item('偏移.100').Dimension.Value = 14.0
        doc.Part.Update()
        report['updated_profile'] = section_pair_profiles.measure(doc, '6')
        report['updated'] = reference_rim.measure(doc)
        assert report['updated']['volume_mm3'] > report['initial']['volume_mm3']
        changed = folder/'RimSegments14.CATPart'
        doc.SaveAs(str(changed))
        doc.Close()
        doc = app.Documents.Open(str(changed))
        report['reopened_updated'] = reference_rim.measure(doc)
        compare_readback(report['reopened_updated'], report['updated'])
        assert hashlib.sha256(source.read_bytes()).hexdigest() == record['sha256']
        report['passed'] = True
        app.ActiveWindow.ActiveViewer.Reframe()
    except Exception as error:
        report['error'] = str(error)
        raise
    finally:
        (folder/'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(str(folder/'result.json'), flush=True)


if __name__ == '__main__':
    main()
