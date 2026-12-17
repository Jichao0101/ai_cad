"""CAD自有文档的释放契约；不拥有流程状态或决定重试策略。"""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib, uuid
from pathlib import Path

_effect_observer = ContextVar('cad_effect_observer', default=None)


@contextmanager
def observe_effects(observer):
    """在当前执行上下文上报文档及保存边界；COM对象不进入观察者。"""
    token = _effect_observer.set(observer)
    try:
        yield
    finally:
        _effect_observer.reset(token)


def record_wheel_trial(index,total,file,phase,row):
    observer=_effect_observer.get()
    if observer is not None:
        observer(dict(kind='wheel_trial',index=index,total=total,file=file,phase=phase,
                      **{key:row[key] for key in ('u_mm','v_mm','length_mm','wheel','rejected') if key in row}))


def declare_stage_scope(folder, path, inputs):
    """登记受审计执行路径：自有文档、只读上游与全新的阶段产物。"""
    root = Path(folder).resolve()
    path = Path(path).resolve()
    if path.parent != root:
        raise ValueError('Stage output must belong to the run directory')
    if any(path.with_suffix(suffix).exists() for suffix in ('', '.CATPart', '.json', '.stp')):
        raise ValueError('Stage output already exists')
    for record in inputs.values():
        if not (root/record['file']).resolve().is_relative_to(root):
            raise ValueError('Stage input must belong to the run directory')
    observer = _effect_observer.get()
    if observer is not None:
        observer({'kind':'scope', 'contract':'isolated_stage_v1'})


def save_document(doc, path, *, save_as=False, previous_sha256=None, export_format=None):
    """核对磁盘写入并上报证据；哈希变化不替代保存重开的几何验证。"""
    path = Path(path)
    if export_format is not None and (save_as or export_format!='stp'):
        raise ValueError('Only explicit STEP export without SaveAs is supported')
    record = {'kind': 'save', 'file': path.name, 'phase': 'started',
              'method': 'ExportData' if export_format else 'SaveAs' if save_as else 'Save'}
    if previous_sha256 is not None:
        record['before_sha256'] = previous_sha256.hex()
    observer = _effect_observer.get()
    try:
        if observer is not None: observer(dict(record))
        if export_format: doc.ExportData(str(path.resolve()), export_format)
        elif save_as: doc.SaveAs(str(path.resolve()))
        else: doc.Save()
        record['phase'] = 'returned'
        if observer is not None: observer(dict(record))
        data = path.read_bytes()
        if not data:
            raise RuntimeError('CAD save produced an empty output')
        actual = hashlib.sha256(data).digest()
        if previous_sha256 is not None and actual == previous_sha256:
            raise RuntimeError('CAD save did not persist new features: output is unchanged from input')
        record.update(phase='verified', sha256=actual.hex(), size_bytes=len(data))
        if observer is not None: observer(dict(record))
    except BaseException as error:
        error.cad_save = dict(record)
        raise


@contextmanager
def acquire_document(app, method, source='Part'):
    """获取并释放本次文档，记录获取异常时结果未知的边界。"""
    if method not in {'Add', 'NewFrom', 'Open'}:
        raise ValueError('Unsupported document acquisition')
    record = {'kind':'document', 'id':uuid.uuid4().hex, 'method':method,
              'source':str(source), 'phase':'acquiring'}
    observer = _effect_observer.get()
    if observer is not None: observer(dict(record))
    try:
        doc = getattr(app.Documents, method)(str(source))
    except BaseException as error:
        record['phase'] = 'acquisition_unknown'
        error.cad_document = dict(record)
        raise
    try:
        with owned_document(doc, source if method=='Open' else None):
            record['phase'] = 'acquired'
            if observer is not None: observer(dict(record))
            yield doc
    except BaseException as error:
        cleanup = getattr(error, 'cad_cleanup', [])
        record['phase'] = cleanup[-1]['status'] if cleanup else 'release_unknown'
        if not hasattr(error,'cad_document'):
            error.cad_document = dict(record)
        # 保留主异常；记录失败时，先前acquired证据仍要求后续核对。
        if observer is not None:
            try: observer(dict(record))
            except BaseException as reporting_error:
                error.add_note('Document evidence write failed: '+str(reporting_error))
        raise
    else:
        record['phase'] = 'closed'
        if observer is not None: observer(dict(record))


@contextmanager
def owned_document(doc, expected_path=None):
    """释放本次拥有的文档；失败时保留主错误及独立的关闭结果。"""
    identity = str(expected_path) if expected_path is not None else 'new_document'
    if expected_path is not None:
        try:
            if Path(doc.FullName).resolve() != Path(expected_path).resolve():
                raise ValueError('CATIA returned a different open document')
        except BaseException as error:
            # 身份未核实的文档可能属于用户；既不修改，也不替用户关闭。
            error.cad_cleanup = [{'document': identity, 'status': 'ownership_unverified'}]
            raise
    primary = None
    try:
        yield doc
    except BaseException as error:
        primary = error
        raise
    finally:
        result = {'document': identity, 'status': 'closed'}
        try:
            doc.Close()
        except BaseException as cleanup_error:
            result.update(status='close_failed', error=str(cleanup_error))
            if primary is None:
                cleanup_error.cad_cleanup = [result]
                raise
            primary.add_note('CAD document cleanup failed: '+str(cleanup_error))
        finally:
            if primary is not None:
                primary.cad_cleanup = [*getattr(primary, 'cad_cleanup', []), result]

