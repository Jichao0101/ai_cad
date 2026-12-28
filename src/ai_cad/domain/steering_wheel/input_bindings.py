"""客户输入快照：固定文件版本和显式对象绑定，不推断几何或继承参考件身份。"""
import copy
import hashlib
import math
import json
import re

from .guide_chain import matching_edges, clock_chains, chain_geometry, spoke_anchor_points
from pathlib import Path


_COLLECTIONS = {'Bodies', 'Shapes', 'Sketches', 'HybridSketches', 'HybridBodies', 'HybridShapes', 'AxisSystems', 'Parameters'}


SELECTION_FIELDS = ('guide_selections', 'section_selections', 'spoke_selections', 'selection_review')
DESIGN_FIELDS = {'sources', 'bindings', *SELECTION_FIELDS}


def _validate_review(review, snapshot):
    """只接收有限的面板选择统计。实际几何始终由选区快照提供。"""
    counts = {key: len(edges) for key, edges in snapshot.get('guide_selections', {}).items()}
    if 'section_selections' in snapshot:
        counts['sections'] = len(snapshot['section_selections'])
    if 'spoke_selections' in snapshot:
        counts.update(middle=2, baffle=2)
    if not isinstance(review, dict) or not counts or set(review) != set(counts):
        raise ValueError('选区记录必须与已确认的各组选区对应')
    for group, row in review.items():
        if isinstance(row, dict) and row.get('method') == 'automatic':
            if (set(row) != {'method','pool','choices','candidates'} or row['choices'] != []
                    or type(row['pool']) is not int or row['pool'] < counts[group]
                    or type(row['candidates']) is not int or row['candidates'] < 1):
                raise ValueError('无效自动识别记录')
            continue
        if (not isinstance(row, dict) or set(row) != {'method','pool','choices'}
                or row['method'] not in ('manual','accepted','edited')
                or type(row['pool']) is not int or row['pool'] < counts[group]
                or not isinstance(row['choices'], list)
                or (row['method'] == 'manual' and row['choices'])
                or (group == 'sections' and row['choices'])
                or (group in ('middle','baffle') and row['method'] != 'manual' and len(row['choices']) != 2)):
            raise ValueError('无效选区来源记录')
        for choice in row['choices']:
            if (not isinstance(choice, list) or len(choice) != 2
                    or not all(type(v) is int for v in choice)
                    or not 1 <= choice[0] <= choice[1] <= 2*row['pool']):
                raise ValueError('无效选区候选序号')
    if len({row['pool'] for group,row in review.items() if group != 'sections'}) > 1:
        raise ValueError('A面选区的候选总数不一致')


def selection_evidence(frozen):
    if not frozen or 'selection_review' not in frozen:
        return {}
    # 不向报告暴露本机输入路径。文件内容、对象、选择和来源共同参与摘要。
    payload = {**frozen, 'sources': {k:v['sha256'] for k,v in frozen['sources'].items()}}
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return {'selection_sha256': digest, 'selection_review': copy.deepcopy(frozen['selection_review'])}


def snapshot(sources, bindings, required_roles, guide_selections=None, section_selections=None, spoke_selections=None, selection_review=None):
    """编译可序列化输入快照；required_roles由服务流程提供，不能来自模型或客户端。"""
    if not isinstance(required_roles, dict) or not required_roles or any(
            not isinstance(role, str) or not role.strip() or family not in {'point', 'curve', 'surface'}
            for role, family in required_roles.items()):
        raise ValueError('Workflow must declare required geometry roles')
    if not isinstance(sources, dict) or not sources or not isinstance(bindings, dict):
        raise ValueError('Explicit sources and bindings required')
    if set(bindings) != set(required_roles):
        raise ValueError('Bindings must match workflow roles exactly')
    normalized = {}
    used = set()
    assigned = {}
    for role, binding in bindings.items():
        if not isinstance(binding, dict) or set(binding) != {'source', 'object_path'}:
            raise ValueError('Binding requires source and object_path')
        identity = binding['source']
        if not isinstance(identity, str) or identity not in sources:
            raise ValueError('Binding refers to an unknown source')
        path = binding['object_path']
        if not isinstance(path, list) or not path:
            raise ValueError('Object path must contain collection/name segments')
        for segment in path:
            if (not isinstance(segment, dict) or set(segment) != {'collection', 'name'}
                    or not isinstance(segment['collection'], str) or segment['collection'] not in _COLLECTIONS
                    or not isinstance(segment['name'], str) or not segment['name'].strip()):
                raise ValueError('Invalid object path segment')
        key = (identity, tuple((segment['collection'], segment['name']) for segment in path))
        if key in assigned:
            raise ValueError(f'“{assigned[key]}”与“{role}”选择了同一个对象，请分别选择。')
        assigned[key] = role
        used.add(identity)
    if used != set(sources):
        raise ValueError('Every selected source must have an explicit role')
    seen_paths = set()
    for identity, source in sources.items():
        if not isinstance(identity, str) or not identity.strip() or not isinstance(source, dict):
            raise ValueError('Invalid source identity')
        if set(source) != {'path', 'sha256', 'unit', 'coordinate_system'}:
            raise ValueError('Source requires path, sha256, unit and coordinate_system')
        if not isinstance(source['path'], str) or not Path(source['path']).is_absolute():
            raise ValueError('Source requires an absolute CATPart path')
        path = Path(source['path']).resolve(strict=True)
        if not path.is_file() or path.suffix.lower() != '.catpart':
            raise ValueError('Source must be a CATPart file')
        if str(path).casefold() in seen_paths:
            raise ValueError('Reuse one source identity for multiple roles in the same file')
        seen_paths.add(str(path).casefold())
        # 当前导入不提供跨文件坐标变换；不能把各零件局部坐标默认为共同坐标。
        if source['unit'] != 'mm' or source['coordinate_system'] != 'design_global':
            raise ValueError('Sources require millimetres and shared design_global coordinates')
        expected = source['sha256']
        if not isinstance(expected, str) or not re.fullmatch('[0-9a-f]{64}', expected):
            raise ValueError('Source requires lowercase SHA256')
        with path.open('rb') as stream:
            actual = hashlib.file_digest(stream, 'sha256').hexdigest()
        if actual != expected:
            raise ValueError('Source version changed: ' + identity)
        normalized[identity] = {**source, 'path': str(path)}
    result = {'sources': normalized, 'bindings': copy.deepcopy(bindings),
              'required_roles': copy.deepcopy(required_roles)}
    if guide_selections is not None:
        if (required_roles.get('A面') != 'surface' or not isinstance(guide_selections, dict)
                or set(guide_selections) not in ({'twelve', 'nine', 'six'}, {'continuous'})):
            raise ValueError('Guide selections require A surface and three clock regions or one continuous chain')
        for edges in guide_selections.values():
            if not isinstance(edges, list) or not edges:
                raise ValueError('Each guide requires selected current-input edges')
            _validate_edges(edges)
        if 'continuous' in guide_selections:
            ordered, _ = chain_geometry(guide_selections['continuous'])
            result['guide_selections'] = {'continuous':copy.deepcopy(ordered)}
        else:
            result['guide_selections'] = copy.deepcopy(clock_chains(guide_selections))
    if section_selections is not None:
        if required_roles.get('A面') != 'surface':
            raise ValueError('Section selections require an A surface binding')
        validate_curves(section_selections)
        result['section_selections'] = copy.deepcopy(section_selections)
    if spoke_selections is not None:
        if (required_roles.get('A面') != 'surface' or not isinstance(spoke_selections, dict)
                or set(spoke_selections) != {'middle', 'baffle'}):
            raise ValueError('Spoke selections require A surface and middle/baffle boundaries')
        for choice in spoke_selections.values():
            if (not isinstance(choice, dict) or set(choice) != {'edges', 'anchor_endpoints'}
                    or not isinstance(choice['edges'], list) or len(choice['edges']) != 2):
                raise ValueError('Spoke boundary requires two selected edges and endpoints')
            _validate_edges(choice['edges'])
            spoke_anchor_points(choice['edges'], choice['anchor_endpoints'])
        result['spoke_selections'] = copy.deepcopy(spoke_selections)
    if selection_review is not None:
        _validate_review(selection_review, result)
        result['selection_review'] = copy.deepcopy(selection_review)
    return result


def verify(frozen):
    """接受提案/执行前复核已固定的快照；绝不以新哈希刷新旧提案。"""
    required = {'sources', 'bindings', 'required_roles'}
    if (not isinstance(frozen, dict) or not required <= set(frozen)
            or set(frozen) - required - set(SELECTION_FIELDS)):
        raise ValueError('Invalid input snapshot')
    checked = snapshot(frozen['sources'], frozen['bindings'], frozen['required_roles'],
                       **{k:frozen[k] for k in SELECTION_FIELDS if k in frozen})
    if checked != frozen:
        raise ValueError('Input snapshot changed during resolution')


def compile_workflow(definition, sources, bindings, guide_selections=None, section_selections=None, spoke_selections=None, selection_review=None):
    """将客户输入编译进任务副本；工序/规则保持登记值，原流程不修改。"""
    roles = definition.get('input_roles', {})
    if not roles:
        raise ValueError('Workflow has no declared input roles')
    frozen = snapshot(sources, bindings, {name: spec['family'] for name, spec in roles.items()}, guide_selections, section_selections, spoke_selections, selection_review)
    original = definition.get('external_objects', {})
    lookup = {}
    for role, spec in roles.items():
        if set(spec) != {'asset', 'binding', 'family'} or spec['asset'] not in original or spec['binding'] not in original[spec['asset']]['objects']:
            raise ValueError('Workflow input role refers to an unknown asset/object')
        key = (spec['asset'], spec['binding'])
        if key in lookup:
            raise ValueError('Workflow assigns multiple roles to the same input object')
        lookup[key] = role
    expected = {(asset, name) for asset, spec in original.items() for name in spec['objects']}
    if set(lookup) != expected:
        raise ValueError('Every external object requires a declared role')
    result = copy.deepcopy(definition)
    if spoke_selections is not None:
        steps = [step for step in result['steps'] if step['operation'] == 'reference_spoke_locators']
        if len(steps) != 1:
            raise ValueError('Workflow must declare exactly one spoke locator step')
        for group, key in [('middle', 'boundary'), ('baffle', 'boundary_sources')]:
            boundary = steps[0]['parameters'][group][key]
            boundary['source_edge_bindings'] = copy.deepcopy(frozen['spoke_selections'][group]['edges'])
            boundary['anchor_endpoints'] = copy.deepcopy(frozen['spoke_selections'][group]['anchor_endpoints'])
    if section_selections is not None:
        steps = [step for step in result['steps'] if step['operation'] == 'section_sources']
        if len(steps) != 1:
            raise ValueError('Workflow must declare exactly one section source step')
        steps[0]['parameters']['curves'] = copy.deepcopy(frozen['section_selections'])
    if guide_selections is not None:
        steps = [step for step in result['steps'] if step['operation'] == 'rim_guides']
        if len(steps) != 1 or set(steps[0]['parameters']['guides']) != {'twelve','nine','six'}:
            raise ValueError('Workflow does not declare the selected rim guides')
        selected = frozen['guide_selections']
        for name, spec in steps[0]['parameters']['guides'].items():
            spec['edges'] = copy.deepcopy(selected['continuous'] if 'continuous' in selected else selected[name])
    ids = {name: 'customer_input_' + str(i) for i, name in enumerate(sorted(frozen['sources']))}
    if set(ids.values()) & {step['output'] for step in result['steps']}:
        raise ValueError('Input IDs conflict with workflow outputs')
    assets = {ids[name]: {**source, 'objects': {}} for name, source in frozen['sources'].items()}
    for role, binding in frozen['bindings'].items():
        asset = ids[binding['source']]
        assets[asset]['objects'][role] = copy.deepcopy(binding['object_path'])
        result['input_roles'][role].update(asset=asset, binding=role)
    for step in result['steps']:
        previous = dict(step['inputs'])
        if step['operation'] == 'design_inputs':
            rewritten = {}
            for name, old in step['parameters']['bindings'].items():
                key = (previous[old['source']], old['binding'])
                role = lookup[key]
                source = ids[frozen['bindings'][role]['source']]
                rewritten[source] = source
                step['parameters']['bindings'][name] = {'source': source, 'binding': role}
            step['inputs'] = rewritten
        else:
            for port, asset in previous.items():
                if asset not in original: continue
                # 非导入工序需明确声明消费哪个对象，不能猜测整份零件用途。
                key = port + '_binding'
                if key not in step['parameters']:
                    raise ValueError('External consumer requires an explicit object binding: ' + step['id'])
                role = lookup[(asset, step['parameters'][key])]
                step['inputs'][port] = ids[frozen['bindings'][role]['source']]
                step['parameters'][key] = role
    result['external_objects'] = assets
    result['input_snapshot'] = frozen
    primary = ids[frozen['bindings']['A面']['source']] if 'A面' in frozen['bindings'] else None
    return result, primary


def _validate_edges(edges):
    seen = []
    for edge in edges:
        if (not isinstance(edge, dict) or set(edge) != {'length_mm', 'samples_mm'}
                or not isinstance(edge['samples_mm'], list) or len(edge['samples_mm']) != 9
                or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                       for v in [edge['length_mm'], *edge['samples_mm']]) or edge['length_mm'] <= 0):
            raise ValueError('Invalid guide edge geometry')
        if matching_edges(edge, seen):
            raise ValueError('Duplicate guide edge selection')
        seen.append(edge)

CURVE_NAMES = tuple(f'Section{clock}Source{i}' for clock in ('12', '6') for i in range(1, 6))


def validate_curves(curves):
    """任务冻结与CAD执行共用曲线角色契约，不在校验时读取CAD。"""
    if not isinstance(curves, dict) or set(curves) != set(CURVE_NAMES):
        raise ValueError('Section source roles must cover five curves at each clock')
    seen = []
    for edge in curves.values():
        if (not isinstance(edge, dict) or set(edge) != {'length_mm','samples_mm'}
                or not isinstance(edge['samples_mm'], list) or len(edge['samples_mm']) != 9
                or any(type(v) not in (int,float) or not math.isfinite(v) for v in [edge['length_mm'],*edge['samples_mm']])
                or edge['length_mm'] <= 0):
            raise ValueError('Invalid section curve selector')
        if matching_edges(edge, seen):
            raise ValueError('Different section roles cannot select the same curve')
        seen.append(edge)
