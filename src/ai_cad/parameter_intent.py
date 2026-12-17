"""仅核对本次用户明确给出的试验值。模型理由、历史建议和检查数值均无授权效力。"""
from decimal import Decimal
import re
import unicodedata

from .steering_wheel.flow import ParameterPolicyError, TRIAL_NAMES


_UNITS = {'mm': r'(?:mm|毫米)', 'deg': r'(?:°|度|deg)', 'ratio': ''}
_PREFIX = r'(?:请)?(?:按本阶段检查报告)?(?:首次|初始|本次)?(?:把|将|设置|修改|调整)?(?:首次|初始)?'
_ASSIGN = r'(?:必须为|指定为|调整为|设置为|修改为|恢复到|恢复至|恢复为|改为|设为|改回|调至|改成|取值为|取|为|=|:)?'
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
                '多项用逗号分隔。可填写“'+label+'恢复默认值”。', parameter=name, label=label,
                unit=spec['unit'], constraint='explicit_trial_required')
        if target is not None:
            basis[name] = {'basis':'explicit_trial', 'value':value, 'unit':spec['unit']}
    return basis


def middle_requirements(text):
    """只认完整的中间段最小间距指令，避免将其他部位或示例数字当作约束。"""
    clauses = re.split(r'[,。;\n、]',unicodedata.normalize('NFKC',text).lower())
    limits = {}
    preference = None
    for clause in clauses:
        clause = re.sub(r'[ \t]+','',clause)
        prefer = re.fullmatch(r'(?:请)?优先增大(?:辐条)?中间段(?:到|与)(a面|开关包络)(?:的)?最小间距', clause)
        fill = re.fullmatch(r'(?:请)?(?:辐条)?中间段(?:尽量|尽可能)填(?:充)?满',clause)
        if prefer or fill:
            target = 'volume_mm3' if fill else ('A面' if prefer[1]=='a面' else '开关包络')
            if preference and preference!=target:
                raise ParameterPolicyError('请只选择一个中间段优化目标。')
            preference = target
            continue
        if '填满' in clause or '填充满' in clause:
            raise ParameterPolicyError('请明确填充区域。可指定“中间段尽可能填满”或“整轮骨架尽可能填满”。')
        if '中间段' not in clause or not re.search('间距|间隙|距离',clause):
            continue
        match = re.fullmatch(r'(?:请)?(?:辐条)?中间段(?:到|与|距)(a面|开关包络)(?:的)?'
                             r'(?:最小(?:间距|间隙|距离)(?:为|至少|不小于|>=|≥)?|'
                             r'(?:间距|间隙|距离)(?:至少|不小于|>=|≥))'
                             r'([0-9]+(?:\.[0-9]+)?)(?:mm|毫米)',clause)
        if not match:
            raise ParameterPolicyError('请单独写“中间段到A面最小间距为数值毫米”或“中间段到开关包络最小间距为数值毫米”。')
        target = 'A面' if match[1]=='a面' else '开关包络'
        value = float(match[2])
        if not 0 < value < float('inf') or limits.setdefault(target,value)!=value:
            raise ParameterPolicyError('中间段最小间距须为唯一的正数，单位为毫米。')
    return limits,preference


def whole_fill_request(text):
    """只匹配完整的正向设计要求，不能吞掉否定、附加限制或其他设计任务。"""
    compact = re.sub(r'\s+', '', unicodedata.normalize('NFKC', text)).rstrip('。.')
    fill = r'(?:尽量|尽可能)(?:填充满|填满|填充)'
    return bool(re.fullmatch(r'(?:请)?(?:构建|生成|设计|绘制|创建)?(?:一个)?(?:'
                             r'整轮(?:骨架)?'+fill+r'(?:的方向盘)?|'
                             r'方向盘(?:骨架)?'+fill+r'|'+fill+r'的方向盘(?:骨架)?)', compact))


def design_objectives(text):
    clauses=re.split(r'[,。;\n、]',unicodedata.normalize('NFKC',text))
    wheel=[]
    middle=[]
    for clause in clauses:
        if whole_fill_request(clause):
            wheel.append('中间段尽可能填满')
        elif '整轮' in clause and re.search('填满|填充满|间距|间隙|距离',clause):
            wheel.append(re.sub('整轮(?:骨架)?','中间段',clause))
        else:
            middle.append(clause)
    limits,priority=middle_requirements(','.join(middle))
    whole,goal=middle_requirements(','.join(wheel))
    if goal not in (None,'volume_mm3'):
        raise ParameterPolicyError('整轮优化当前只支持“整轮骨架尽可能填满”与最小间距下限。')
    return limits,priority,whole,goal


def middle_limits(text):
    return middle_requirements(text)[0]
