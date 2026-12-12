"""在 Windows 共享冲突时只重试已写完的元数据替换，不重放 CAD 操作。"""
import os
import time


def replace_metadata(temporary, destination):
    for delay in (0, .05, .15, .4):
        if delay:
            time.sleep(delay)
        try:
            os.replace(temporary, destination)
            return
        except PermissionError as error:
            if getattr(error, 'winerror', None) not in (5, 32) or delay == .4:
                raise
