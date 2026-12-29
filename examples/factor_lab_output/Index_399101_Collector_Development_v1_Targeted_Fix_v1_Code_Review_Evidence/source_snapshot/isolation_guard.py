"""IsolationGuard：初始化即拒绝保护区 capture 根，写入前后复核真实路径。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Iterable, Optional

from .constants import PROTECTED_ROOTS
from .timeutil import to_utc_iso, utc_now

# macOS / BSD：打开后读取 fd 对应真实路径，缩小 TOCTOU 窗口。
_F_GETPATH = 50


class GuardDenied(PermissionError):
    """写入或初始化被 IsolationGuard 拒绝。"""

    def __init__(self, reason: str, event: dict):
        super().__init__(reason)
        self.reason = reason
        self.event = event


class IsolationGuard:
    """所有文件写入必须经过本 Guard。初始化失败不得在保护区落盘。"""

    def __init__(
        self,
        capture_root: Path,
        protected_roots: Optional[Iterable[Path]] = None,
        extra_protected: Optional[Iterable[Path]] = None,
        inject_before_mkdir=None,
    ):
        roots = list(protected_roots) if protected_roots is not None else list(PROTECTED_ROOTS)
        if extra_protected:
            roots.extend(extra_protected)
        self.protected_roots = [Path(p).resolve() for p in roots]
        self.deny_events = []
        self.inject_before_open = None
        self.inject_before_mkdir = inject_before_mkdir
        self._writing_deny_log = False
        requested = Path(capture_root)
        # 初始化阶段只检查，不创建目录；失败时不得在保护区写 deny 日志。
        info = self.inspect(requested)
        reason = self._root_deny_reason(requested, info)
        if reason:
            event = self._memory_deny_event(info, reason)
            raise GuardDenied(reason, event)
        self.capture_root = Path(info["realpath"])
        if self.inject_before_mkdir:
            self.inject_before_mkdir(self.capture_root)
        # 创建前再次复核，防止父路径在检查后被替换。
        info_again = self.inspect(requested)
        reason_again = self._root_deny_reason(requested, info_again)
        if reason_again:
            event = self._memory_deny_event(info_again, reason_again)
            raise GuardDenied(reason_again, event)
        self.capture_root = Path(info_again["realpath"])
        self.capture_root.mkdir(parents=True, exist_ok=True)
        # 创建后复核真实路径，防止 mkdir 落到被替换的保护区。
        post = self.inspect(self.capture_root)
        post_reason = self._root_deny_reason(self.capture_root, post)
        if post_reason:
            event = self._memory_deny_event(post, post_reason)
            raise GuardDenied(post_reason, event)
        self.capture_root = Path(post["realpath"])

    def _root_deny_reason(self, requested: Path, info: dict) -> Optional[str]:
        """判断 capture 根本身是否落入保护区或发生符号链接逃逸。"""
        real = Path(info["realpath"])
        canonical = Path(info["canonical_path"])
        if ".." in Path(info["requested_path"]).parts:
            return "PATH_ESCAPE"
        if self._is_protected(real) or self._is_protected(canonical):
            return "PROTECTED_PATH"
        requested_path = Path(info["requested_path"])
        if requested_path.exists() and requested_path.is_symlink() and self._is_protected(real):
            return "SYMLINK_ESCAPE"
        if canonical != real and self._is_protected(real):
            return "SYMLINK_ESCAPE"
        return None

    def _is_protected(self, path: Path) -> bool:
        for protected in self.protected_roots:
            if path == protected or self._is_under(path, protected):
                return True
        return False

    def _realpath_for_check(self, path: Path) -> Path:
        """解析已存在路径或其最近存在父路径上的符号链接。"""
        current = path
        missing = []
        while not current.exists() and current != current.parent:
            missing.append(current.name)
            current = current.parent
        resolved = current.resolve()
        for name in reversed(missing):
            resolved = resolved / name
        return resolved

    def inspect(self, requested: Path) -> dict:
        """返回规范化与真实路径检查结果，不执行写入。"""
        requested_path = Path(requested)
        canonical = Path(os.path.abspath(str(requested_path)))
        normalized = Path(os.path.normpath(str(canonical)))
        real = self._realpath_for_check(normalized)
        return {
            "requested_path": str(requested_path),
            "canonical_path": str(normalized),
            "realpath": str(real),
        }

    def _is_under(self, path: Path, root: Path) -> bool:
        try:
            path.resolve().relative_to(root.resolve())
            return True
        except Exception:
            try:
                path.relative_to(root)
                return True
            except Exception:
                return False

    def check_write(self, requested: Path, *, allow_existing: bool = False) -> dict:
        """检查写路径；失败抛出 GuardDenied。"""
        info = self.inspect(requested)
        real = Path(info["realpath"])
        canonical = Path(info["canonical_path"])
        reason = None

        if ".." in Path(info["requested_path"]).parts:
            reason = "PATH_ESCAPE"

        if reason is None and not self._is_under(real, self.capture_root) and real != self.capture_root:
            if self._is_under(canonical, self.capture_root):
                reason = "SYMLINK_ESCAPE" if canonical != real else "PATH_ESCAPE"
            else:
                reason = "OUTSIDE_CAPTURE_ROOT"

        if self._is_protected(real):
            reason = "PROTECTED_PATH"

        if reason:
            event = self._deny_event(info, reason)
            raise GuardDenied(reason, event)
        return info

    def _memory_deny_event(self, info: dict, reason: str) -> dict:
        """初始化失败只记内存事件，避免向保护区写 deny 日志。"""
        event = {
            "event_ts": to_utc_iso(utc_now()),
            "module": "IsolationGuard",
            "requested_path": info["requested_path"],
            "canonical_path": info["canonical_path"],
            "realpath": info["realpath"],
            "deny_reason": reason,
            "target_trade_date": "",
            "capture_id": "",
            "action": "DENIED",
            "persisted": False,
        }
        self.deny_events.append(event)
        return event

    def _deny_event(self, info: dict, reason: str, target_trade_date: str = "", capture_id: str = "") -> dict:
        event = {
            "event_ts": to_utc_iso(utc_now()),
            "module": "IsolationGuard",
            "requested_path": info["requested_path"],
            "canonical_path": info["canonical_path"],
            "realpath": info["realpath"],
            "deny_reason": reason,
            "target_trade_date": target_trade_date,
            "capture_id": capture_id,
            "action": "DENIED",
            "persisted": True,
        }
        self.deny_events.append(event)
        log_path = self.capture_root / "logs" / "deny_events.jsonl"
        # deny 日志本身也必须落在已通过初始化检查的 capture 根内，禁止 Path.open 旁路。
        self._append_guarded_log(log_path, (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8"))
        return event

    def _append_guarded_log(self, requested: Path, data: bytes) -> None:
        """Guard 内部追加日志；失败只保留内存事件，避免递归写 deny。"""
        if self._writing_deny_log:
            return
        self._writing_deny_log = True
        try:
            info = self.inspect(requested)
            dest = Path(info["realpath"])
            if self._is_protected(dest) or (dest != self.capture_root and not self._is_under(dest, self.capture_root)):
                return
            self._ensure_parent(dest.parent)
            self._revalidate(requested, dest)
            flags = os.O_CREAT | os.O_WRONLY | os.O_APPEND
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            fd = os.open(str(dest), flags, 0o644)
            try:
                self._verify_fd_under_root(fd, dest)
                os.write(fd, data)
                os.fsync(fd)
            finally:
                os.close(fd)
        except Exception:
            # 日志落盘失败不得改写保护区，也不得再次触发 deny 写盘。
            return
        finally:
            self._writing_deny_log = False

    def _revalidate(self, requested: Path, expected_real: Path) -> dict:
        """写入前再次解析真实路径，发现替换则拒绝。"""
        info = self.inspect(requested)
        real = Path(info["realpath"])
        if real != expected_real:
            event = self._deny_event(info, "TOCTOU_PATH_CHANGED")
            raise GuardDenied("TOCTOU_PATH_CHANGED", event)
        if self._is_protected(real) or (
            real != self.capture_root and not self._is_under(real, self.capture_root)
        ):
            event = self._deny_event(info, "PROTECTED_PATH" if self._is_protected(real) else "OUTSIDE_CAPTURE_ROOT")
            raise GuardDenied(event["deny_reason"], event)
        return info

    def _ensure_parent(self, directory: Path) -> None:
        """创建父目录前复核其真实路径仍位于 capture 根内。"""
        info = self.inspect(directory)
        real = Path(info["realpath"])
        if self._is_protected(real) or (real != self.capture_root and not self._is_under(real, self.capture_root)):
            event = self._deny_event(info, "PROTECTED_PATH" if self._is_protected(real) else "OUTSIDE_CAPTURE_ROOT")
            raise GuardDenied(event["deny_reason"], event)
        directory.mkdir(parents=True, exist_ok=True)
        after = Path(self.inspect(directory)["realpath"])
        if after != real and (self._is_protected(after) or not self._is_under(after, self.capture_root)):
            event = self._deny_event(self.inspect(directory), "TOCTOU_PATH_CHANGED")
            raise GuardDenied("TOCTOU_PATH_CHANGED", event)

    def _verify_fd_under_root(self, fd: int, dest: Path) -> None:
        """打开后核对 fd 真实路径，防止打开瞬间被换成保护区文件。"""
        actual = dest
        try:
            import fcntl

            raw = fcntl.fcntl(fd, _F_GETPATH, b"\0" * 1024)
            text = raw.split(b"\0", 1)[0].decode("utf-8")
            if text:
                actual = Path(text)
        except Exception:
            actual = dest.resolve()
        if self._is_protected(actual) or (actual != self.capture_root and not self._is_under(actual, self.capture_root)):
            event = self._deny_event(self.inspect(actual), "TOCTOU_PATH_CHANGED")
            raise GuardDenied("TOCTOU_PATH_CHANGED", event)

    def write_new_bytes(self, requested: Path, data: bytes) -> Path:
        """新建文件写入；目标已存在则拒绝覆盖。"""
        info = self.check_write(requested, allow_existing=False)
        dest = Path(info["realpath"])
        if self.inject_before_open:
            self.inject_before_open(dest)
        self._revalidate(requested, dest)
        self._ensure_parent(dest.parent)
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(str(dest), flags, 0o644)
        except FileExistsError as exc:
            event = self._deny_event(info, "OVERWRITE_DENIED")
            raise GuardDenied("OVERWRITE_DENIED", event) from exc
        except OSError as exc:
            event = self._deny_event(info, "TOCTOU_PATH_CHANGED")
            raise GuardDenied("TOCTOU_PATH_CHANGED", event) from exc
        try:
            self._verify_fd_under_root(fd, dest)
            os.write(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        self._fsync_dir(dest.parent)
        return dest

    def append_bytes(self, requested: Path, data: bytes) -> Path:
        """append-only 追加；仍须通过路径隔离检查。"""
        info = self.check_write(requested, allow_existing=True)
        dest = Path(info["realpath"])
        if self.inject_before_open:
            self.inject_before_open(dest)
        self._revalidate(requested, dest)
        self._ensure_parent(dest.parent)
        flags = os.O_CREAT | os.O_WRONLY | os.O_APPEND
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        fd = os.open(str(dest), flags, 0o644)
        try:
            self._verify_fd_under_root(fd, dest)
            os.write(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        return dest

    def write_state_bytes(self, requested: Path, data: bytes) -> Path:
        """仅允许更新 capture 根内的状态文件，不得用于 raw/manifest。"""
        info = self.check_write(requested, allow_existing=True)
        dest = Path(info["realpath"])
        if dest.name != "state.json":
            raise GuardDenied("STATE_WRITE_RESTRICTED", self._deny_event(info, "OUTSIDE_CAPTURE_ROOT"))
        self._ensure_parent(dest.parent)
        tmp = dest.with_name(dest.name + f".tmp.{os.getpid()}")
        if tmp.exists():
            # 残留 state tmp 必须经 Guard 删除，禁止直接旁路 unlink。
            self.unlink_tmp(tmp)
        self.write_new_bytes(tmp, data)
        self._revalidate(tmp, Path(self.inspect(tmp)["realpath"]))
        os.replace(str(tmp), str(dest))
        self._fsync_dir(dest.parent)
        return dest

    def unlink_tmp(self, requested: Path) -> None:
        """仅允许删除 capture 根内、文件名含 .tmp. 的临时文件。"""
        info = self.check_write(requested, allow_existing=True)
        dest = Path(info["realpath"])
        if ".tmp." not in dest.name:
            raise GuardDenied("TMP_UNLINK_RESTRICTED", self._deny_event(info, "OUTSIDE_CAPTURE_ROOT"))
        self._revalidate(requested, dest)
        if dest.exists():
            dest.unlink()

    def unlink_probe(self, requested: Path) -> None:
        """仅允许删除 capture 根内 health 探测文件。"""
        info = self.check_write(requested, allow_existing=True)
        dest = Path(info["realpath"])
        if dest.parent.name != "health" or not dest.name.startswith("probe_"):
            raise GuardDenied("PROBE_UNLINK_RESTRICTED", self._deny_event(info, "OUTSIDE_CAPTURE_ROOT"))
        self._revalidate(requested, dest)
        if dest.exists():
            dest.unlink()

    def probe_writable(self) -> bool:
        """对 capture 根做本地可写探测；失败返回 False，不抛到保护区。"""
        probe = self.capture_root / "health" / f"probe_{os.getpid()}.tmp.probe"
        try:
            self.write_new_bytes(probe, b"ok")
            self.unlink_tmp(probe)
            return True
        except Exception:
            return False

    def _fsync_dir(self, directory: Path) -> None:
        """对目录做持久化同步，降低崩溃后目录项丢失风险。"""
        fd = os.open(str(directory), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
