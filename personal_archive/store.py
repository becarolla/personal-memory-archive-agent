"""单文件权威存储、操作系统跨进程锁和原子替换。

``store.json`` 是唯一权威数据：条目、候选、来源注册表、版本历史（嵌在
条目内）和审计都在同一个 JSON 文档里，因此一次 ``os.replace`` 就把权威
数据与版本历史一起提交。``entries/*.md`` 只是从权威数据生成的阅读视图。
跨进程锁优先使用 Windows ``msvcrt.locking``，POSIX 使用 ``fcntl.flock``；
锁由操作系统在进程结束时释放，锁文件持久保留，不删除/重建。
"""

from __future__ import annotations

import contextlib
import errno
import json
import os
import time
import uuid
from pathlib import Path
from typing import Any, Iterator

if os.name == "nt":
    import msvcrt
else:  # POSIX
    import fcntl

from .errors import (
    CorruptStoreError,
    StoreBusyError,
    StoreNotInitializedError,
)
from .util import utcnow

SCHEMA_VERSION = 1
TOP_LEVEL_KEYS = frozenset(
    {"schema_version", "created_at", "updated_at", "entries", "candidates", "sources", "audit"}
)
_LOCK_BUSY_ERRNOS = {
    errno.EACCES,
    errno.EAGAIN,
    errno.EDEADLK,
    getattr(errno, "EWOULDBLOCK", errno.EAGAIN),
}
_LOCK_BUSY_WINERRORS = {33, 36}  # ERROR_LOCK_VIOLATION / ERROR_SHARING_BUFFER_EXCEEDED


def _is_lock_busy(exc: OSError) -> bool:
    if getattr(exc, "winerror", None) in _LOCK_BUSY_WINERRORS:
        return True
    return exc.errno in _LOCK_BUSY_ERRNOS



def _fsync_dir(path: Path) -> None:
    """尽力 fsync 目录；Windows 不支持打开目录时静默跳过。"""

    try:
        fd = os.open(str(path), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def atomic_write_text(path: Path, text: str) -> None:
    """同目录临时文件 + fsync + os.replace，避免半写入。"""

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        for attempt in range(10):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                # Windows 上目标文件可能刚被只读打开；短暂重试。
                if attempt == 9:
                    raise
                time.sleep(0.02)
        _fsync_dir(path.parent)
    finally:
        if tmp.exists():
            with contextlib.suppress(OSError):
                tmp.unlink()


def dumps_state(state: dict[str, Any]) -> str:
    return (
        json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )


class Store:
    def __init__(self, home: Path | str):
        self.home = Path(home)
        self.state_path = self.home / "store.json"
        self.entries_dir = self.home / "entries"
        self.lock_path = self.home / ".lock"

    def exists(self) -> bool:
        return self.state_path.is_file()

    def initialize(self) -> bool:
        """幂等初始化；返回是否新建了存储。"""

        self.home.mkdir(parents=True, exist_ok=True)
        self.entries_dir.mkdir(parents=True, exist_ok=True)
        with self.lock():
            if self.state_path.exists():
                return False
            now = utcnow()
            state: dict[str, Any] = {
                "schema_version": SCHEMA_VERSION,
                "created_at": now,
                "updated_at": now,
                "entries": {},
                "candidates": {},
                "sources": {},
                "audit": [],
            }
            atomic_write_text(self.state_path, dumps_state(state))
            return True

    def load(self) -> dict[str, Any]:
        try:
            raw = self._read_text_with_retry()
        except FileNotFoundError as exc:
            raise StoreNotInitializedError(
                f"工作区尚未初始化: {self.home}；请先运行 init"
            ) from exc
        try:
            state = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise CorruptStoreError(
                f"权威数据不是合法 JSON: {self.state_path} ({exc.msg})"
            ) from exc
        self._validate_state(state)
        return state

    def _read_text_with_retry(self) -> str:
        last_error: OSError | None = None
        for _ in range(10):
            try:
                return self.state_path.read_text(encoding="utf-8")
            except PermissionError as exc:  # Windows 上可能和 replace 交错
                last_error = exc
                time.sleep(0.02)
        assert last_error is not None
        raise last_error

    def _validate_state(self, state: Any) -> None:
        if not isinstance(state, dict):
            raise CorruptStoreError("权威数据顶层必须是对象")
        missing = sorted(TOP_LEVEL_KEYS - set(state))
        if missing:
            raise CorruptStoreError(f"权威数据缺少字段: {', '.join(missing)}")
        extra = sorted(set(state) - TOP_LEVEL_KEYS)
        if extra:
            raise CorruptStoreError(f"权威数据含未知字段: {', '.join(extra)}")
        if state.get("schema_version") != SCHEMA_VERSION:
            raise CorruptStoreError(
                f"不支持的 schema_version: {state.get('schema_version')!r}"
            )
        for key in ("entries", "candidates", "sources"):
            if not isinstance(state.get(key), dict):
                raise CorruptStoreError(f"{key} 必须是对象")
        if not isinstance(state.get("audit"), list):
            raise CorruptStoreError("audit 必须是数组")

    def commit(self, state: dict[str, Any]) -> None:
        """提交完整状态；调用方必须已持有锁。"""

        state["schema_version"] = SCHEMA_VERSION
        state["updated_at"] = utcnow()
        atomic_write_text(self.state_path, dumps_state(state))

    def entry_markdown_path(self, entry_id: str) -> Path:
        return self.entries_dir / f"{entry_id}.md"

    @contextlib.contextmanager
    def lock(self, *, timeout: float = 10.0) -> Iterator[None]:
        """操作系统自动释放的跨进程锁，等待 timeout 秒。

        Windows 使用 ``msvcrt.locking``，POSIX 使用 ``fcntl.flock``。锁文件
        一旦创建就持久保留，绝不在持锁或释放时删除/重建；这样所有进程始
        终锁同一个文件对象。进程异常退出时由操作系统释放字节锁，不需要
        stale 超时，也不会让暂停很久的活写入者被接管。
        """

        self.home.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(self.lock_path), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            deadline = time.monotonic() + timeout
            while True:
                try:
                    self._try_lock(fd)
                    break
                except OSError as exc:
                    if not _is_lock_busy(exc):
                        raise
                    if time.monotonic() >= deadline:
                        raise StoreBusyError(
                            f"等待存储锁超时（{timeout:g}s）: {self.lock_path}"
                        ) from exc
                    time.sleep(0.05)
            try:
                yield
            finally:
                self._unlock(fd)
        finally:
            os.close(fd)

    @staticmethod
    def _try_lock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        if os.name == "nt":
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    @staticmethod
    def _unlock(fd: int) -> None:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            if os.name == "nt":
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            # fd 关闭本身也会释放操作系统锁；不要在这里删除锁文件。
            pass

