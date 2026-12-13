"""从登记的骨架工序、运行器失效算法与实际检查表导出参数影响。"""
import hashlib
import json
from pathlib import Path

from ai_cad.steering_wheel import checks, flow


def describe_parameters(definition):
    summary = flow.describe(definition)
    steps = flow.ordered_steps(definition)
    output = {}
    for name, spec in summary['parameters'].items():
        effect = summary['parameter_effects'][name]
        direct = effect['direct_steps']
        if not direct:
            raise ValueError('Unbound parameter: '+name)
        consumers = {s['id']:s['parameter_bindings'][name] for s in summary['steps'] if s['id'] in direct}
        technical, engineering = {}, {}
        for step in steps:
            if step['id'] not in direct:
                continue
            declared = {r['id'] for r in step.get('checks', [])}
            for rule in checks.rules_for(step):
                group = technical if rule['id'] in declared else engineering
                group.setdefault(step['id'], []).append(rule['id'])
        formula = None
        if name == 'baffle_thickness_mm':
            formula = '中性面偏置 = 底部预留 + 厚度/2，双向各拉伸厚度/2，0078 辐板段两侧薄壁各为厚度/2。见 reference_baffle.py 和 reference_spoke.py'
        if any(path.startswith('/wrap_layers_mm/') for paths in consumers.values() for path in paths):
            formula = '12 点总厚 = 皮革 + 垫层 + 发泡，五条带符号偏置为前四负、末条正。见 section_pair_offsets.validate'
        output[name] = {
            'default':spec['default'], 'unit':spec['unit'], 'source':spec['source'],
            'trial_names':spec.get('trial_names', []),
            'declared_technical_bounds':{k:spec[k] for k in ('min','max') if k in spec},
            'business_range_status':spec.get('business_range_status','not_provided'),
            'consumers':consumers, 'derived_relation':formula, 'affected_steps':effect['affected_steps'],
            'review_again':[s['id'] for s in steps if s.get('requires_confirmation') and s['id'] in effect['affected_steps']],
            'consumer_technical_checks':technical, 'consumer_engineering_rules':engineering,
            'approved_adjustment_direction':None, 'business_freeze_conditions':spec.get('freeze'),
            'business_range':spec.get('business_range'),
            'effective_bounds':flow.parameter_limits(name, spec),
        }
    return output


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    source = root/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json'
    result = {'workflow_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
              'scope':'同一工序的检查不一定能判定某一参数。空边界表示流程未声明数值上下限，原子操作仍有几何约束。空值表示尚无记录，不能据此自主调参。',
              'parameters':describe_parameters(json.loads(source.read_text(encoding='utf8')))}
    (root/'migration/armature-parameter-effects.json').write_text(
        json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
