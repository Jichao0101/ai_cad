"""从step2工作副本复现辐板；技术失败保留现场，不标记工程通过。"""
import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from projects.steering_wheel.reference_baffle import create_profile, create_solid, assemble_and_mirror


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='原始step2 CATPart')
    args = parser.parse_args()
    source = args.source.resolve(strict=True)
    if source.suffix.lower() != '.catpart':
        parser.error('source must be a CATPart')
    run = ROOT / 'runs' / datetime.now().strftime('reference-baffle-%Y%m%d-%H%M%S-%f')
    run.mkdir(parents=True)
    target = run / (run.name + '.CATPart')
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    shutil.copy2(source, target)
    specification = json.loads((ROOT / 'projects/steering_wheel/reference_baffle.json').read_text(encoding='utf-8'))
    report = {'source': str(source), 'source_sha256': source_hash,
              'file': str(target), 'status': 'building', 'passed': False,
              'ds_status': 'not_evaluated', 'confirmation': 'not_requested'}
    import win32com.client
    doc = None
    try:
        app = win32com.client.GetActiveObject('CATIA.Application')
        doc = app.Documents.Open(str(target))
        if Path(doc.FullName).resolve() != target.resolve():
            doc = None
            raise RuntimeError('CATIA returned a different open document')
        doc.Activate()
        sketch = create_profile(doc, specification)
        body = create_solid(doc, sketch, specification)
        report['baffle_volume_mm3'] = doc.GetWorkbench('SPAWorkbench').GetMeasurable(
            doc.Part.CreateReferenceFromObject(body)).Volume * 1e9
        assemble_and_mirror(doc, body)
        report['status'] = 'assembled_pending_comparison'
        report['volume_mm3'] = doc.GetWorkbench('SPAWorkbench').GetMeasurable(
            doc.Part.CreateReferenceFromObject(doc.Part.MainBody)).Volume * 1e9
    except Exception as exc:
        report.update(status='technical_failure', error=str(exc))
    finally:
        if doc is not None:
            try:
                doc.Save()
                report['partial_saved'] = True
            except Exception as exc:
                report['save_error'] = str(exc)
        report['source_unchanged'] = hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
        (run / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(report, ensure_ascii=False))
    return 2 if report['status'] == 'technical_failure' else 0


if __name__ == '__main__':
    raise SystemExit(main())
