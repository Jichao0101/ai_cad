"""客户输入快照：固定文件版本和显式对象绑定，不推断几何或继承参考件身份。"""
import copy
import hashlib
import re
from pathlib import Path


_COLLECTIONS = {'Bodies', 'Shapes', 'Sketches', 'HybridSketches', 'HybridBodies', 'HybridShapes', 'AxisSystems', 'Parameters'}


def snapshot(sources, bindings, required_roles):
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
    return {'sources': normalized, 'bindings': copy.deepcopy(bindings),
            'required_roles': copy.deepcopy(required_roles)}


def verify(frozen):
    """接受提案/执行前复核已固定的快照；绝不以新哈希刷新旧提案。"""
    if not isinstance(frozen, dict) or set(frozen) != {'sources', 'bindings', 'required_roles'}:
        raise ValueError('Invalid input snapshot')
    checked = snapshot(frozen['sources'], frozen['bindings'], frozen['required_roles'])
    if checked != frozen:
        raise ValueError('Input snapshot changed during resolution')
