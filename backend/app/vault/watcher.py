"""Windows NTFS / 跨平台笔记库磁盘热监听与自写回声抑制状态机。

核心不变量（源自 Windows NTFS watchfiles 隔离原型验证）：
1. 应用内写入记录为 ``self_writes[key] = (content_sha256, monotonic_now + 2.0)``，
   在完整 TTL 窗口内持续匹配，绝不在首条事件上 pop（Windows 原子替换会连续派发 2 条 FS 事件）。
2. 对外派发的 ``external_note_changed`` / ``external_note_deleted`` 通知按 ``(rel_path, disk_sha256)`` 去重。
3. 严格遵守 Vault 统一隔离墙（``store.is_isolated_path``）：私密目录（保护开启时）、``.conflict-``、
   ``_memories/``、``_inbox/`` 与任何 ``.`` 开头隐藏文件/目录绝不触发外部变更通知。
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import sys
import threading
import time
from pathlib import Path
from typing import Any

from .. import db
from . import parser as P
from . import store

log = logging.getLogger("kw.vault.watcher")

__all__ = [
    "SELF_WRITE_TTL_SECONDS",
    "VaultWatcher",
    "get_watcher",
    "reset_watcher",
    "record_self_write",
    "record_self_delete",
]

SELF_WRITE_TTL_SECONDS = 2.0
_DELETED_SENTINEL = "__DELETED__"
_MAX_INLINE_CONTENT_CHARS = 262_144
_CASE_INSENSITIVE_FS = sys.platform in ("win32", "darwin")


def _norm_key(rel_path: str) -> str:
    clean = str(rel_path or "").strip().replace("\\", "/").lstrip("/")
    return clean.lower() if _CASE_INSENSITIVE_FS else clean


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class VaultWatcher:
    """笔记库磁盘热监听器：自写回声抑制 + (rel_path, disk_sha256) 去重 + 实时 SSE 广播。"""

    def __init__(self, *, self_write_ttl: float = SELF_WRITE_TTL_SECONDS) -> None:
        self.self_write_ttl = float(self_write_ttl)
        # Prototype-verified invariant #1:
        # self_writes[key] = (content_sha256, monotonic_now + ttl); never pop on first match.
        self.self_writes: dict[str, tuple[str, float]] = {}
        # Prototype-verified invariant #2:
        # Deduplicate outbound external_note_changed notifications by (rel_path, disk_sha256).
        self._last_emitted: dict[str, str] = {}
        self._snapshot: dict[str, Any] = {}
        self._watched_root: Path | None = None
        self._root_poll_interval: float = 0.25
        self._subscribers: set[tuple[asyncio.AbstractEventLoop | None, asyncio.Queue]] = set()
        self._lock = threading.Lock()
        self._stop_event: asyncio.Event | None = None
        self._task: asyncio.Task | None = None
        self._running = False

    @property
    def running(self) -> bool:
        return bool(self._running and self._task is not None and not self._task.done())

    def _purge_expired_locked(self, now: float) -> None:
        expired = [k for k, (_sha, exp) in self.self_writes.items() if exp < now]
        for k in expired:
            self.self_writes.pop(k, None)

    def record_self_write(
        self,
        rel_path: str,
        data_or_sha256: bytes | str,
        *,
        ttl: float | None = None,
    ) -> str:
        """登记应用自身写入的字节内容或 SHA-256，并在整个 TTL 窗口内保持匹配不 pop。"""
        sha = _sha256_bytes(data_or_sha256) if isinstance(data_or_sha256, (bytes, bytearray)) else str(data_or_sha256)
        key = _norm_key(rel_path)
        if not key:
            return sha
        now = time.monotonic()
        dur = self.self_write_ttl if ttl is None else float(ttl)
        with self._lock:
            self._purge_expired_locked(now)
            self.self_writes[key] = (sha, now + dur)
            self._last_emitted[key] = sha
        return sha

    def record_self_delete(self, rel_path: str, *, ttl: float | None = None) -> None:
        """登记应用自身删除的笔记，抑制紧随其后的删除回声。"""
        key = _norm_key(rel_path)
        if not key:
            return
        now = time.monotonic()
        dur = self.self_write_ttl if ttl is None else float(ttl)
        with self._lock:
            self._purge_expired_locked(now)
            self.self_writes[key] = (_DELETED_SENTINEL, now + dur)
            self._last_emitted[key] = _DELETED_SENTINEL

    def _is_self_write(self, key: str, disk_sha256: str, now: float) -> bool:
        """判断当前盘面状态是否属于应用自身写入窗口内回声（绝不 pop 命中记录）。"""
        with self._lock:
            self._purge_expired_locked(now)
            rec = self.self_writes.get(key)
            if rec is None:
                return False
            expected_sha, expires_at = rec
            return now <= expires_at and disk_sha256 == expected_sha

    def _dedup_and_mark(self, key: str, disk_sha256: str) -> bool:
        """返回 True 表示应派发新通知并更新去重记录；False 表示该 (rel_path, disk_sha256) 已派发过。"""
        with self._lock:
            if self._last_emitted.get(key) == disk_sha256:
                return False
            self._last_emitted[key] = disk_sha256
            return True

    def subscribe(self, *, maxsize: int = 64) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
        try:
            loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        with self._lock:
            self._subscribers.add((loop, q))
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        with self._lock:
            self._subscribers = {(lp, sq) for (lp, sq) in self._subscribers if sq is not q}

    def close_subscribers(self) -> None:
        """向全部 SSE 订阅队列派发 None 结束哨兵，确保服务停机不挂起。"""
        with self._lock:
            subs = list(self._subscribers)
        for lp, q in subs:
            self._enqueue(lp, q, None)

    @staticmethod
    def _enqueue(lp: asyncio.AbstractEventLoop | None, q: asyncio.Queue, item: Any) -> None:
        def _put() -> None:
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(item)
            except asyncio.QueueFull:
                pass

        if lp is not None:
            if not lp.is_running():
                return
            try:
                if asyncio.get_running_loop() is lp:
                    _put()
                    return
            except RuntimeError:
                pass
            try:
                lp.call_soon_threadsafe(_put)
            except RuntimeError:
                pass
            return
        _put()

    def _broadcast(self, event: dict[str, Any]) -> None:
        with self._lock:
            subs = list(self._subscribers)
        for lp, q in subs:
            self._enqueue(lp, q, event)

    def _rel_if_watchable(self, abs_path: Path | str) -> str | None:
        """将绝对路径映射为合法的受监听相对路径；隐藏/非 Markdown/隔离目录一律返回 None。"""
        try:
            root = store.vault_root()
            p = Path(abs_path)
            if not p.is_absolute():
                p = root / p
            resolved = p.resolve()
            if not resolved.is_relative_to(root):
                return None
            rel = resolved.relative_to(root).as_posix()
        except (OSError, ValueError):
            return None
        if not rel or rel == ".":
            return None
        parts = rel.split("/")
        if any(not seg or seg.startswith(".") for seg in parts):
            return None
        if not rel.lower().endswith(store.NOTE_EXT):
            return None
        if store.is_isolated_path(rel):
            return None
        return rel

    def process_fs_path(self, abs_path: Path | str) -> dict[str, Any] | None:
        """处理单条文件系统变更路径：执行隔离过滤、自写抑制、SHA-256 去重、索引同步与广播。"""
        rel = self._rel_if_watchable(abs_path)
        if rel is None:
            return None

        full = store.vault_root() / rel
        key = _norm_key(rel)
        now = time.monotonic()

        if not full.is_file():
            if self._is_self_write(key, _DELETED_SENTINEL, now):
                return None
            # 仅对索引中确实存在的笔记派发删除事件，忽略瞬态临时文件（大小写不敏感文件系统对齐规范路径）
            if _CASE_INSENSITIVE_FS:
                idx_row = db.q1("SELECT path FROM notes WHERE lower(path)=lower(?)", (rel,))
            else:
                idx_row = db.q1("SELECT path FROM notes WHERE path=?", (rel,))
            if not idx_row:
                return None
            canon_rel = str(idx_row["path"] or rel)
            if not self._dedup_and_mark(key, _DELETED_SENTINEL):
                return None
            try:
                store._remove_index(canon_rel)
                store._relink()
            except Exception as exc:  # noqa: BLE001
                log.warning("外部删除索引同步失败 %s: %s", canon_rel, exc)
            ev = {
                "type": "external_note_deleted",
                "path": canon_rel,
                "sha256": _DELETED_SENTINEL,
                "ts": time.time(),
            }
            self._broadcast(ev)
            return ev

        data: bytes | None = None
        st = None
        for attempt in range(2):
            try:
                data = full.read_bytes()
                st = full.stat()
                break
            except OSError:
                if attempt == 0:
                    time.sleep(0.025)
                else:
                    return None
        if data is None or st is None:
            return None

        disk_sha256 = _sha256_bytes(data)
        if self._is_self_write(key, disk_sha256, now):
            return None
        if not self._dedup_and_mark(key, disk_sha256):
            return None

        text, encoding_name = store.decode_markdown_bytes(data)
        parsed = P.parse_markdown(text, rel)
        try:
            info = store._index_file(rel, data=data)
            store._relink(None if (info["new"] or info["aliases_changed"]) else [rel])
        except Exception as exc:  # noqa: BLE001
            log.warning("外部修改索引同步失败 %s: %s", rel, exc)

        ev = {
            "type": "external_note_changed",
            "path": rel,
            "sha256": disk_sha256,
            "mtime": st.st_mtime,
            "size": st.st_size,
            "encoding": encoding_name,
            "title": parsed["title"],
            "content": text if len(text) <= _MAX_INLINE_CONTENT_CHARS else None,
            "ts": time.time(),
        }
        self._broadcast(ev)
        return ev

    async def _watch_loop(self) -> None:
        try:
            from watchfiles import awatch
        except ImportError:
            log.warning("watchfiles 未安装，跳过笔记库磁盘热监听")
            return

        stop_event = self._stop_event
        assert stop_event is not None

        try:
            while not stop_event.is_set():
                root = store.vault_root()
                if self._watched_root is not None and root != self._watched_root:
                    with self._lock:
                        self._snapshot.clear()
                        self._last_emitted.clear()
                        self.self_writes.clear()
                self._watched_root = root
                root.mkdir(parents=True, exist_ok=True)

                def _watch_filter(_change: Any, path_str: str, _root: Path = root) -> bool:
                    try:
                        p = Path(path_str)
                        if not p.name.lower().endswith(store.NOTE_EXT):
                            return False
                        if p.name.startswith("."):
                            return False
                        rel_parts = p.resolve().relative_to(_root).parts
                        return not any(seg.startswith(".") for seg in rel_parts)
                    except Exception:  # noqa: BLE001
                        return False

                cycle_stop = asyncio.Event()

                async def _monitor_root_or_stop(_root: Path = root, _cstop: asyncio.Event = cycle_stop) -> None:
                    while not stop_event.is_set():
                        if store.vault_root() != _root:
                            _cstop.set()
                            return
                        try:
                            await asyncio.wait_for(stop_event.wait(), timeout=self._root_poll_interval)
                        except asyncio.TimeoutError:
                            continue
                    _cstop.set()

                monitor_task = asyncio.create_task(_monitor_root_or_stop(), name="kw-vault-root-monitor")
                try:
                    async for changes in awatch(
                        root,
                        watch_filter=_watch_filter,
                        debounce=120,
                        step=40,
                        stop_event=cycle_stop,
                        recursive=True,
                    ):
                        if stop_event.is_set() or store.vault_root() != root:
                            break
                        seen_paths: set[str] = set()
                        for _change, path_str in changes:
                            norm = path_str.lower() if _CASE_INSENSITIVE_FS else path_str
                            if norm in seen_paths:
                                continue
                            seen_paths.add(norm)
                            try:
                                await asyncio.to_thread(self.process_fs_path, path_str)
                            except Exception as exc:  # noqa: BLE001
                                log.debug("处理磁盘事件异常 %s: %s", path_str, exc)
                finally:
                    monitor_task.cancel()
                    try:
                        await monitor_task
                    except asyncio.CancelledError:
                        pass
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.warning("笔记库磁盘热监听循环退出: %s", exc)
        finally:
            self._running = False

    async def start(self) -> None:
        if self.running:
            return
        self._stop_event = asyncio.Event()
        self._running = True
        self._task = asyncio.create_task(self._watch_loop(), name="kw-vault-watcher")

    async def stop(self) -> None:
        self._running = False
        if self._stop_event is not None:
            self._stop_event.set()
        self.close_subscribers()
        task = self._task
        self._task = None
        if task is not None and not task.done():
            try:
                await asyncio.wait_for(task, timeout=1.5)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass


_WATCHER_LOCK = threading.Lock()
_WATCHER: VaultWatcher | None = None


def get_watcher() -> VaultWatcher:
    global _WATCHER
    with _WATCHER_LOCK:
        if _WATCHER is None:
            _WATCHER = VaultWatcher()
        return _WATCHER


def reset_watcher() -> VaultWatcher:
    global _WATCHER
    with _WATCHER_LOCK:
        if _WATCHER is not None:
            _WATCHER.close_subscribers()
        _WATCHER = VaultWatcher()
        return _WATCHER


def record_self_write(rel_path: str, data_or_sha256: bytes | str, *, ttl: float | None = None) -> str:
    return get_watcher().record_self_write(rel_path, data_or_sha256, ttl=ttl)


def record_self_delete(rel_path: str, *, ttl: float | None = None) -> None:
    get_watcher().record_self_delete(rel_path, ttl=ttl)
