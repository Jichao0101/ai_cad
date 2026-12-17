"""B00外部CATPart输入核对：原件只读，运行使用独立副本。"""
import hashlib,shutil,uuid
from pathlib import Path
from contextlib import ExitStack
from .cad_documents import acquire_document
from ai_cad import cad_session


class InputSelectionError(ValueError):
    """输入对象或选区不再满足角色要求，阶段副本尚未保存。"""
    def __init__(self, role, message):
        super().__init__(message)
        self.role = role


def selected_edge(role, selector, candidates):
    """只在读取到有效候选池后区分零匹配与多解，保留需纠正的具体角色。"""
    from ai_cad.guide_chain import matching_edges
    indices = matching_edges(selector,candidates)
    if len(indices) != 1:
        detail = f'有 {len(indices)} 条匹配边' if indices else '没有匹配边'
        raise InputSelectionError(role, f'{role}在当前几何中{detail}，请重新载入设计输入以更新自动识别结果。')
    return indices[0]


def resolve_object(part,path):
    """逐层匹配名称且要求唯一；不采用FindObjectByName的首个同名结果。"""
    current=part
    allowed={'Bodies','Shapes','Sketches','HybridSketches','HybridBodies','HybridShapes','AxisSystems','Parameters'}
    if not isinstance(path,list) or not path:raise ValueError('Object path must contain collection/name segments')
    for segment in path:
        if segment.get('collection') not in allowed or not isinstance(segment.get('name'),str):
            raise ValueError('Invalid object path segment')
        collection=getattr(current,segment['collection'])
        matches=[collection.Item(i) for i in range(1,collection.Count+1) if collection.Item(i).Name==segment['name']]
        if len(matches)!=1:raise ValueError('Expected unique object: '+segment['name']+'; found '+str(len(matches)))
        current=matches[0]
    return current


def load(folder,manifest, *, roles=None, symmetry=None):
    """返回已核对的阶段资产及缺项；清单未满足时不进入建模。"""
    from . import design_inputs
    records={};issues=[];candidates=[]
    geometry = {}
    bindings = {(spec['asset'],spec['binding']):(role,spec['family'])
                for role,spec in (roles or {}).items()}
    for logical_id,spec in manifest.items():
        try:
            source=Path(spec['path'])
            if not source.is_absolute() or source.suffix.lower()!='.catpart':raise ValueError('Expected absolute CATPart path')
            if spec['unit']!='mm':raise ValueError('Explicit millimetre input required; unit conversion is not implemented')
            if spec['coordinate_system'] not in {'design_global','part_local'}:raise ValueError('Input must explicitly declare design_global or part_local coordinates')
            if not isinstance(spec['objects'],dict) or not spec['objects']:raise ValueError('Required object bindings are missing')
            expected=spec['sha256']
            if not isinstance(expected,str) or len(expected)!=64 or any(c not in '0123456789abcdef' for c in expected):
                raise ValueError('Expected lowercase SHA256 fingerprint')
            if not source.is_file():raise ValueError('Input file is missing: '+str(source))
            if hashlib.sha256(source.read_bytes()).hexdigest()!=expected:raise ValueError('Input file differs from declared SHA256')
            candidates.append((logical_id,spec,source))
        except (KeyError,ValueError,OSError,TypeError) as error:
            issues.append({'object_id':logical_id,'category':'input_manifest','message':str(error)})
    if issues:return {},issues
    if roles:
        declared = {(asset, key) for asset,spec in manifest.items() for key in spec['objects']}
        if set(bindings) != declared or len(bindings) != len(roles):
            raise ValueError('输入角色与运行文件绑定不一致')
    if not candidates:return {},[]
    app=cad_session.connect()
    for logical_id,spec,source in candidates:
        copied=folder/('input-'+uuid.uuid4().hex+'.CATPart')
        with ExitStack() as owned:
            try:
                shutil.copyfile(source,copied)
                if hashlib.sha256(copied.read_bytes()).hexdigest()!=spec['sha256']:raise ValueError('Source changed while copying')
                # 文件副本保留原SHA256；会话内用NewFrom创建独立身份，避开已打开原件的UUID。
                doc=owned.enter_context(acquire_document(app, 'NewFrom', copied))
                for name,path in spec['objects'].items():
                    try:
                        feature = resolve_object(doc.Part,path)
                    except Exception as error:
                        issues.append({'object_id':logical_id,'binding':name,'category':'input_object','message':str(error)})
                        continue
                    if roles:
                        role,family = bindings[logical_id,name]
                        try:
                            geometry[role] = design_inputs.inspect_role(doc,feature,role,family,symmetry)
                        except InputSelectionError as error:
                            issues.append({'object_id':logical_id,'binding':role,'category':'input_geometry','message':str(error)})
                measured = {role:geometry[role] for (asset,_),(role,_) in bindings.items()
                            if asset==logical_id and role in geometry}
                records[logical_id]={'file':copied.name,'sha256':spec['sha256'],'measurements':measured,'input_manifest':spec}
            except Exception as error:
                if hasattr(error,'cad_document'):raise
                issues.append({'object_id':logical_id,'category':'input_open','message':str(error)})
    if not issues and roles and symmetry:
        try:
            design_inputs.check_symmetry_inputs(symmetry, geometry)
        except ValueError as error:
            issues.append({'category':'input_geometry','binding':'对称基准','message':str(error)})
    return ({} if issues else records),issues
