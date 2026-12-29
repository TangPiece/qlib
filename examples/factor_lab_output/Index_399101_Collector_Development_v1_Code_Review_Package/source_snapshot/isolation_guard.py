"""IsolationGuard：规范化路径、解析符号链接，拒绝保护区与 capture 根外写入。"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

from .constants import PROTECTED_ROOTS
from .timeutil import to_utc_iso, utc_now


class GuardDenied(PermissionError):
    """写入被 IsolationGuard 拒绝。"""

    def __init__(self, reason: str, event: dict):
        super().__init__(reason)
        self.reason = reason
        self.event = event


class IsolationGuard:
    """所有文件写入必须经过本 Guard。"""

    def __init__(
        self,
        capture_root: Path,
        protected_roots: Optional[Iterable[Path]] = None,
        extra_protected: Optional[Iterable[Path]] = None,
    ):
        self.capture_root = Path(capture_root).resolve()
        roots = list(protected_roots) if protected_roots is not None else list(PROTECTED_ROOTS)
        if extra_protected:
            roots.extend(extra_protected)
        self.protected_roots = [Path(p).resolve() for p in roots]
        self.deny_events = []
        self.capture_root.mkdir(parents=True, exist_ok=True)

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
        # 先按字面规范化，再解析符号链接。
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

        # 请求路径含 `..` 一律拒绝，避免只靠字符串前缀漏检穿越。
        if ".." in Path(info["requested_path"]).parts:
            reason = "PATH_ESCAPE"

        if reason is None and not self._is_under(real, self.capture_root) and real != self.capture_root:
            # 若字面路径在 capture 根下但真实路径逃逸，记 SYMLINK_ESCAPE。
            if self._is_under(canonical, self.capture_root):
                reason = "SYMLINK_ESCAPE" if canonical != real else "PATH_ESCAPE"
            else:
                reason = "OUTSIDE_CAPTURE_ROOT"

        for protected in self.protected_roots:
            if real == protected or self._is_under(real, protected):
                reason = "PROTECTED_PATH"
                break

        if reason is None and (not allow_existing) and Path(info["realpath"]).exists() and Path(requested).exists():
            # 最终文件已存在时由调用方按覆盖规则处理；这里不直接判 OVERWRITE。
            pass

        if reason:
            event = self._deny_event(info, reason)
            raise GuardDenied(reason, event)
        return info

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
        }
        self.deny_events.append(event)
        # 越权事件写入 capture 根内，避免旁路。
        log_path = self.capture_root / "logs" / "deny_events.jsonl"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        return event

    def write_new_bytes(self, requested: Path, data: bytes) -> Path:
        """新建文件写入；目标已存在则拒绝覆盖。"""
        info = self.check_write(requested, allow_existing=False)
        dest = Path(info["realpath"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        try:
            fd = os.open(str(dest), flags, 0o644)
        except FileExistsError as exc:
            event = self._deny_event(info, "OVERWRITE_DENIED")
            raise GuardDenied("OVERWRITE_DENIED", event) from exc
        try:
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
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("ab") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        return dest

    def write_state_bytes(self, requested: Path, data: bytes) -> Path:
        """仅允许更新 capture 根内的状态文件，不得用于 raw/manifest。"""
        info = self.check_write(requested, allow_existing=True)
        dest = Path(info["realpath"])
        if dest.name != "state.json":
            raise GuardDenied("STATE_WRITE_RESTRICTED", self._deny_event(info, "OUTSIDE_CAPTURE_ROOT"))
        dest.parent.mkdir(parents=True, exist_ok=True)
        # 状态文件允许替换；临时文件仍必须新建，禁止旁路覆盖写。
        tmp = dest.with_name(dest.name + f".tmp.{os.getpid()}")
        if tmp.exists():
            tmp.unlink()
        self.write_new_bytes(tmp, data)
        os.replace(str(tmp), str(dest))
        self._fsync_dir(dest.parent)
        return dest

    def _fsync_dir(self, directory: Path) -> None:
        """对目录做持久化同步，降低崩溃后目录项丢失风险。"""
        fd = os.open(str(directory), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
