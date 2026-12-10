"""CAD自有文档的释放契约；不拥有流程状态或决定重试策略。"""
from contextlib import contextmanager
from pathlib import Path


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

