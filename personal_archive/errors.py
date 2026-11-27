"""归档命令的异常类型与稳定退出码。"""

from __future__ import annotations


class ArchiveError(Exception):
    """所有可预期错误的基类。"""

    exit_code = 2


class ValidationError(ArchiveError):
    """输入不合法。"""

    exit_code = 2


class ConflictError(ArchiveError):
    """与已有状态冲突（重复 ID、过期版本、状态不允许等）。"""

    exit_code = 5


class NotFoundError(ArchiveError):
    """条目或候选不存在。"""

    exit_code = 4


class ViewDeniedError(ArchiveError):
    """当前任务视图不允许返回该内容。"""

    exit_code = 3


class StoreNotInitializedError(ArchiveError):
    """工作区尚未初始化。"""

    exit_code = 2


class StoreBusyError(ArchiveError):
    """等待存储锁超时。"""

    exit_code = 2


class CorruptStoreError(ArchiveError):
    """权威数据文件损坏或结构不受支持。"""

    exit_code = 2
