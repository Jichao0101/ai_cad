"""Native sketch port, scoped to one host and worker invocation."""
from contextlib import contextmanager
from contextvars import ContextVar

_port = ContextVar("sketch_port")


@contextmanager
def bind(backend, host):
    token = _port.set((backend, host))
    try:
        yield
    finally:
        _port.reset(token)


def position_sketch(document, directory, *, sketch, axis, plane):
    backend, host = _port.get()
    return backend.position_sketch(host, document, directory, sketch=sketch, axis=axis, plane=plane)


def create_section_offset(document, directory, *, sketch, source, axis, offset_mm):
    backend, host = _port.get()
    return backend.create_section_offset(host, document, directory, sketch=sketch, source=source,
                                         axis=axis, offset_mm=offset_mm)


def create_internal_section_offset(document, directory, *, sketch, source, axis, offset_mm):
    backend, host = _port.get()
    return backend.create_internal_section_offset(host, document, directory, sketch=sketch,
                                                  source=source, axis=axis, offset_mm=offset_mm)


def read_offsets(document, directory):
    backend, host = _port.get()
    return backend.read_offsets(host, document, directory)
