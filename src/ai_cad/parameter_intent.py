"""仅核对本次用户明确给出的试验值。模型理由、历史建议和检查数值均无授权效力。"""
from decimal import Decimal
import re
import unicodedata

from .steering_wheel.flow import ParameterPolicyError, TRIAL_NAMES


_UNITS = {'mm': r'(?:mm|毫米)', 'deg': r'(?:°|度|deg)', 'ratio': ''}
_PREFIX = r'(?:请)?(?:按本阶段检查报告)?(?:首次|初始|本次)?(?:把|将|设置|修改|调整)?(?:首次|初始)?'
_ASSIGN = r'(?:必须为|指定为|调整为|设置为|修改为|改为|设为|改回|调至|改成|取值为|取|为|=|:)?'
_NUMBER = r'[+-]?(?:\d+(?:\.\d+)?|\.\d+)'


def _target(clauses, spec, names):
    labels = '|'.join(map(re.escape, names))
    unit = _UNITS[spec['unit']]
    pattern = re.compile(_PREFIX + '(?:' + labels + ')' + _ASSIGN +
                         '(?P<value>' + _NUMBER + ')' + unit)
    values = set()
    for clause in clauses:
        if not re.search(labels, clause):
            continue
        match = pattern.fullmatch(clause)
        if match:
            values.add(Decimal(match['value']))
        elif re.fullmatch(_PREFIX + '(?:' + labels + ')(?:沿用|恢复|使用|保持|改回|按)默认值?', clause):
            values.add(Decimal(str(spec['default'])))
        else:
            return None, True
    return (next(iter(values)), False) if len(values) == 1 else (None, bool(values))


def trial_basis(workflow, proposal, requirement, *, initial):
    """无批准范围时允许初始默认值。非默认试验和后续修改都需要本轮明确目标。"""
    if proposal['decision'] != 'propose':
        return {}
    text = unicodedata.normalize('NFKC', requirement).lower().replace('−', '-')
    text = re.sub(r'(?<=\d)(?:[ \t]+|,)(?=\d)', '?', text)
    clauses = [re.sub(r'[ \t]+', '', c) for c in re.split(r'[,。;\n、]', text)]
    changes = proposal['parameters']
    basis = {}
    for name, spec in workflow['parameters'].items():
        names = TRIAL_NAMES.get(name)
        if not names or spec.get('business_range_status') == 'approved':
            continue
        target, ambiguous = _target(clauses, spec, names)
        value = changes.get(name, spec.get('default') if initial else None)
        if ambiguous or (target is not None and (value is None or Decimal(str(value)) != target)) or (
                target is None and name in changes and (not initial or value != spec['default'])):
            label = names[0]
            unit = {'mm':'毫米','deg':'度','ratio':''}[spec['unit']]
            raise ParameterPolicyError(
                f'{label}缺少唯一明确的试验值，或提案与指定值不符。请单独写“{label}为数值{unit}”，'
                '多项用逗号分隔。可填写“'+label+'恢复默认值”。')
        if target is not None:
            basis[name] = {'basis':'explicit_trial', 'value':value, 'unit':spec['unit']}
    return basis
