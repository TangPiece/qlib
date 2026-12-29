"""IsolationGuard：目录 fd + 相对路径操作，无法验证时拒绝，不静默降级。"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Iterable, Optional

from .constants import PROTECTED_ROOTS
from .timeutil import to_utc_iso, utc_now

# macOS / BSD：打开后读取 fd 对应真实路径。失败不得回退到路径解析后继续操作。
_F_GETPATH = 50


class GuardDenied(PermissionError):
    """写入或初始化被 IsolationGuard 拒绝。"""

    def __init__(self, reason: str, event: dict):
        super().__init__(reason)
        self.reason = reason
        self.event = event


class IsolationGuard:
    """所有文件操作必须经过本 Guard。初始化失败不得在保护区落盘。"""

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
        self.inject_before_replace = None
        self.inject_before_unlink = None
        self.inject_before_read = None
        # 以下注入点只用于定点测试复现检查/打开/写入窗口，生产路径保持为空。
        self.inject_after_root_check = None
        self.inject_after_open = None
        self.inject_before_write = None
        self.inject_during_write = None
        self.inject_after_write = None
        self.inject_before_fsync = None
        self.inject_fgetpath_fail = False
        self.inject_fgetpath_fail_on_file = False
        self.inject_dirfd_mismatch = False
        self.inject_short_write = False
        self.inject_zero_write = False
        self.inject_fsync_fail = False
        self.inject_unlink_fail = False
        self._writing_deny_log = False
        # 根目录一旦确认移入保护区或身份失效，后续拒绝只记内存，避免 dirfd 继续写入保护区。
        self.root_boundary_compromised = False
        self.capture_root_fd = None
        self.capture_root_dev = None
        self.capture_root_ino = None
        self.cleanup_events = []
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
        self.capture_root_fd = self._open_dirfd_abs(self.capture_root)
        self._assert_dirfd_matches_root(self.capture_root_fd)
        st = os.fstat(self.capture_root_fd)
        self.capture_root_dev = st.st_dev
        self.capture_root_ino = st.st_ino
        # 打开后再核验实际目录对象身份，不能只依赖初始化时的路径字符串。
        self._assert_root_still_safe()

    def close(self) -> None:
        """关闭 capture 根目录 fd。"""
        if self.capture_root_fd is not None:
            os.close(self.capture_root_fd)
            self.capture_root_fd = None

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

    def _under_capture(self, path: Path) -> bool:
        return path == self.capture_root or self._is_under(path, self.capture_root)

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
        # 根已失守或正在写 deny 日志时只保留内存事件，禁止沿已移动 dirfd 写入保护区。
        if self._writing_deny_log or self.root_boundary_compromised or self._root_fd_currently_protected():
            event["persisted"] = False
            return event
        log_path = self.capture_root / "logs" / "deny_events.jsonl"
        # deny 日志本身也必须走目录 fd 追加，禁止 Path.open 旁路。
        self._append_guarded_log(log_path, (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8"))
        return event

    def _fd_path_raw(self, fd: int) -> Optional[Path]:
        """无副作用读取 fd 真实路径；失败返回 None，供拒绝路径判断是否可落盘。"""
        try:
            import fcntl

            raw = fcntl.fcntl(fd, _F_GETPATH, b"\0" * 1024)
            text = raw.split(b"\0", 1)[0].decode("utf-8")
            return Path(text) if text else None
        except Exception:
            return None

    def _root_fd_currently_protected(self) -> bool:
        """判断已打开根 fd 当前是否落在保护区。无法核验时按失守处理。"""
        if self.capture_root_fd is None:
            return False
        actual = self._fd_path_raw(self.capture_root_fd)
        if actual is None:
            return True
        return self._is_protected(actual)

    def _mark_root_compromised(self) -> None:
        self.root_boundary_compromised = True

    def _run_inject(self, hook, *args) -> None:
        if hook:
            hook(*args)

    def _recheck_mutation_boundary(self, file_fd: Optional[int] = None) -> None:
        """写入过程中复核根与文件 fd。发现移动或替换立即拒绝，不继续写。"""
        if not self._writing_deny_log:
            self._assert_root_still_safe()
        if file_fd is not None:
            self._assert_under_root_fd(file_fd)

    def _assert_root_still_safe(self) -> None:
        """核验已打开根目录 fd 的对象身份与当前位置；移入保护区则拒绝。"""
        if self.capture_root_fd is None:
            event = self._memory_deny_event(self.inspect(self.capture_root), "ROOT_FD_MISSING")
            raise GuardDenied("ROOT_FD_MISSING", event)
        if self.root_boundary_compromised:
            event = self._memory_deny_event(self.inspect(self.capture_root), "ROOT_MOVED_TO_PROTECTED")
            raise GuardDenied("ROOT_MOVED_TO_PROTECTED", event)
        st = os.fstat(self.capture_root_fd)
        if self.capture_root_dev is not None and (st.st_dev != self.capture_root_dev or st.st_ino != self.capture_root_ino):
            self._mark_root_compromised()
            event = self._memory_deny_event(self.inspect(self.capture_root), "ROOT_IDENTITY_CHANGED")
            raise GuardDenied("ROOT_IDENTITY_CHANGED", event)
        # 路径当前对象若仍存在，必须与已打开 fd 是同一 inode；被替换或变成符号链接则拒绝。
        try:
            path_st = os.lstat(self.capture_root)
        except FileNotFoundError:
            path_st = None
        if path_st is not None and (
            stat.S_ISLNK(path_st.st_mode)
            or not stat.S_ISDIR(path_st.st_mode)
            or path_st.st_dev != st.st_dev
            or path_st.st_ino != st.st_ino
        ):
            self._mark_root_compromised()
            event = self._memory_deny_event(self.inspect(self.capture_root), "ROOT_PATH_FD_MISMATCH")
            raise GuardDenied("ROOT_PATH_FD_MISMATCH", event)
        actual = self._fd_path(self.capture_root_fd)
        if self._is_protected(actual):
            # 根已进入保护区：只记内存拒绝，不得再通过 dirfd 写 deny 日志。
            self._mark_root_compromised()
            event = self._memory_deny_event(self.inspect(actual), "ROOT_MOVED_TO_PROTECTED")
            raise GuardDenied("ROOT_MOVED_TO_PROTECTED", event)
        # 根目录若被重命名到非保护区，更新记录路径，后续相对操作仍绑定同一 inode。
        if actual.resolve() != self.capture_root.resolve():
            self.capture_root = actual.resolve()
        # 检查通过后立即允许测试注入，用于复现 check-then-open 窗口。
        self._run_inject(self.inject_after_root_check, self.capture_root)
        if self.inject_after_root_check:
            # 注入可能移动根目录，必须立刻再核验，不能把检查结果带到后续 open。
            self.inject_after_root_check = None
            self._assert_root_still_safe()

    def _write_all(self, fd: int, data: bytes) -> None:
        """循环写满全部字节；短写继续，零字节写入视为失败。每段写后复核边界。"""
        self._run_inject(self.inject_before_write, fd)
        if self.inject_before_write:
            self.inject_before_write = None
            self._recheck_mutation_boundary(fd)
        view = memoryview(data)
        written = 0
        first = True
        # 测试注入 during_write 时按小块写，便于复现写入过程中的移动窗口。
        step = 32 if self.inject_during_write or self.inject_short_write else len(data) or 1
        while written < len(data):
            chunk = view[written:written + step]
            if self.inject_zero_write:
                n = 0
            elif self.inject_short_write and first and len(chunk) > 1:
                n = os.write(fd, chunk[:1])
            else:
                n = os.write(fd, chunk)
            first = False
            if n <= 0:
                raise OSError("ZERO_WRITE")
            written += n
            if self.inject_during_write:
                hook = self.inject_during_write
                self.inject_during_write = None
                hook(fd, written)
            # 每段写入后复核。若根已移入保护区，停止后续字节，不能假装窗口已关闭。
            self._recheck_mutation_boundary(fd)
        self._run_inject(self.inject_after_write, fd)
        if self.inject_after_write:
            self.inject_after_write = None
            self._recheck_mutation_boundary(fd)

    def _fsync_fd(self, fd: int) -> None:
        self._run_inject(self.inject_before_fsync, fd)
        if self.inject_before_fsync:
            self.inject_before_fsync = None
            self._recheck_mutation_boundary(fd)
        if self.inject_fsync_fail:
            raise OSError("FSYNC_FAILED")
        os.fsync(fd)
        self._recheck_mutation_boundary(fd)

    def _cleanup_created_file(self, parent_fd: int, name: str, created_fd: int, info: dict) -> dict:
        """仅当目录项仍指向刚创建的同一 inode 时才删除残留空文件。"""
        result = {"name": name, "cleaned": False, "reason": None}
        try:
            created = os.fstat(created_fd)
            current = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
            if current.st_dev != created.st_dev or current.st_ino != created.st_ino:
                result["reason"] = "INODE_MISMATCH"
                self.cleanup_events.append(result)
                return result
            if self.inject_unlink_fail:
                result["reason"] = "UNLINK_FAILED"
                self.cleanup_events.append(result)
                return result
            os.unlink(name, dir_fd=parent_fd)
            result["cleaned"] = True
        except Exception as exc:
            result["reason"] = f"CLEANUP_FAILED:{exc}"
        self.cleanup_events.append(result)
        if not result["cleaned"] and not self.root_boundary_compromised and not self._root_fd_currently_protected():
            # 无法安全清理时留下明确证据。根已失守时禁止再向该 inode 写审计文件。
            try:
                evidence = self.capture_root / "audit" / f"unsafe_residual_{name}.json"
                payload = json.dumps(result, ensure_ascii=False).encode("utf-8")
                if not self.exists_nofollow(evidence):
                    self.write_new_bytes(evidence, payload)
            except Exception:
                pass
        return result

    def _open_existing_dirfd(self, requested: Path) -> Optional[int]:
        """打开已存在目录 fd，缺失时返回 None，枚举过程不得 mkdir。"""
        requested = Path(requested)
        if requested == self.capture_root:
            fd = os.dup(self.capture_root_fd)
            self._assert_under_root_fd(fd)
            return fd
        parts = self._rel_parts(requested)
        fd = os.dup(self.capture_root_fd)
        try:
            self._assert_dirfd_matches_root(fd)
            for name in parts:
                try:
                    next_fd = os.open(name, self._dir_flags(), dir_fd=fd)
                except FileNotFoundError:
                    os.close(fd)
                    return None
                os.close(fd)
                fd = next_fd
                self._assert_under_root_fd(fd)
            return fd
        except Exception:
            os.close(fd)
            raise

    def listdir_nofollow(self, requested: Path) -> list:
        """通过目录 fd 枚举 capture 根内目录；符号链接目录项直接拒绝。"""
        self._assert_root_still_safe()
        requested = Path(requested)
        self.check_write(requested, allow_existing=True)
        fd = self._open_existing_dirfd(requested)
        if fd is None:
            return []
        try:
            names = []
            for name in os.listdir(fd):
                st = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if stat.S_ISLNK(st.st_mode):
                    event = self._deny_event(self.inspect(requested / name), "SYMLINK_ESCAPE")
                    raise GuardDenied("SYMLINK_ESCAPE", event)
                names.append(name)
            return sorted(names)
        finally:
            os.close(fd)

    def _fd_path(self, fd: int) -> Path:
        """读取 fd 真实路径；失败则拒绝，不得回退 dest.resolve()。"""
        file_only_fail = False
        try:
            file_only_fail = self.inject_fgetpath_fail_on_file and not stat.S_ISDIR(os.fstat(fd).st_mode)
        except Exception:
            file_only_fail = self.inject_fgetpath_fail_on_file
        if self.inject_fgetpath_fail or file_only_fail:
            event = self._deny_event(self.inspect(self.capture_root), "FD_PATH_UNVERIFIED")
            raise GuardDenied("FD_PATH_UNVERIFIED", event)
        try:
            import fcntl

            raw = fcntl.fcntl(fd, _F_GETPATH, b"\0" * 1024)
            text = raw.split(b"\0", 1)[0].decode("utf-8")
        except Exception as exc:
            event = self._deny_event(self.inspect(self.capture_root), "FD_PATH_UNVERIFIED")
            raise GuardDenied("FD_PATH_UNVERIFIED", event) from exc
        if not text:
            event = self._deny_event(self.inspect(self.capture_root), "FD_PATH_UNVERIFIED")
            raise GuardDenied("FD_PATH_UNVERIFIED", event)
        return Path(text)

    def _assert_under_root_fd(self, fd: int) -> Path:
        actual = self._fd_path(fd)
        if self.inject_dirfd_mismatch:
            event = self._deny_event(self.inspect(actual), "DIRFD_TARGET_MISMATCH")
            raise GuardDenied("DIRFD_TARGET_MISMATCH", event)
        if self._is_protected(actual) or not self._under_capture(actual):
            if self._is_protected(actual):
                self._mark_root_compromised()
            event = self._deny_event(self.inspect(actual), "TOCTOU_PATH_CHANGED")
            raise GuardDenied("TOCTOU_PATH_CHANGED", event)
        return actual

    def _assert_dirfd_matches_root(self, fd: int) -> None:
        actual = self._fd_path(fd)
        if actual.resolve() != self.capture_root.resolve():
            event = self._deny_event(self.inspect(actual), "DIRFD_TARGET_MISMATCH")
            raise GuardDenied("DIRFD_TARGET_MISMATCH", event)

    def _dir_flags(self) -> int:
        flags = os.O_RDONLY
        if hasattr(os, "O_DIRECTORY"):
            flags |= os.O_DIRECTORY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        return flags

    def _open_dirfd_abs(self, directory: Path) -> int:
        fd = os.open(str(directory), self._dir_flags())
        try:
            self._assert_under_root_fd(fd)
        except Exception:
            os.close(fd)
            raise
        return fd

    def _rel_parts(self, requested: Path) -> tuple:
        info = self.inspect(requested)
        real = Path(info["realpath"])
        try:
            rel = real.relative_to(self.capture_root)
        except ValueError:
            # 目标尚不存在时，用规范化路径相对 capture 根。
            canonical = Path(info["canonical_path"])
            rel = canonical.relative_to(self.capture_root)
        parts = rel.parts
        if not parts or any(p in {"", ".", ".."} for p in parts):
            event = self._deny_event(info, "PATH_ESCAPE")
            raise GuardDenied("PATH_ESCAPE", event)
        return parts

    def _ensure_parent_dirfd(self, parts: tuple) -> int:
        """从 capture 根 fd 逐级打开/创建父目录，返回父目录 fd。"""
        fd = os.dup(self.capture_root_fd)
        try:
            self._assert_dirfd_matches_root(fd)
            for name in parts[:-1]:
                try:
                    next_fd = os.open(name, self._dir_flags(), dir_fd=fd)
                except FileNotFoundError:
                    # 创建子目录前再次复核根边界，避免沿已移动 dirfd 在保护区 mkdir。
                    if not self._writing_deny_log:
                        self._assert_root_still_safe()
                    os.mkdir(name, 0o755, dir_fd=fd)
                    next_fd = os.open(name, self._dir_flags(), dir_fd=fd)
                os.close(fd)
                fd = next_fd
                self._assert_under_root_fd(fd)
            return fd
        except Exception:
            os.close(fd)
            raise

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

    def write_new_bytes(self, requested: Path, data: bytes) -> Path:
        """新建文件写入；目标已存在则拒绝覆盖。"""
        if not self._writing_deny_log:
            self._assert_root_still_safe()
        info = self.check_write(requested, allow_existing=False)
        dest = Path(info["realpath"])
        if self.inject_before_open:
            self.inject_before_open(dest)
        self._revalidate(requested, dest)
        # 打开前再次复核根身份，缩小检查与相对创建之间的窗口。
        self._assert_root_still_safe()
        parts = self._rel_parts(requested)
        parent_fd = self._ensure_parent_dirfd(parts)
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            # 相对创建前再核一次根边界，缩小 check-then-open 窗口。
            if not self._writing_deny_log:
                self._assert_root_still_safe()
            fd = os.open(parts[-1], flags, 0o644, dir_fd=parent_fd)
        except GuardDenied:
            os.close(parent_fd)
            raise
        except FileExistsError as exc:
            os.close(parent_fd)
            event = self._deny_event(info, "OVERWRITE_DENIED")
            raise GuardDenied("OVERWRITE_DENIED", event) from exc
        except OSError as exc:
            os.close(parent_fd)
            event = self._deny_event(info, "TOCTOU_PATH_CHANGED")
            raise GuardDenied("TOCTOU_PATH_CHANGED", event) from exc
        try:
            try:
                self._run_inject(self.inject_after_open, fd)
                if self.inject_after_open:
                    self.inject_after_open = None
                # 打开后、写入前复核。该窗口只能检测并清理本次新建文件，不能宣称零竞态。
                self._recheck_mutation_boundary(fd)
                self._write_all(fd, data)
                self._fsync_fd(fd)
                self._recheck_mutation_boundary(fd)
            except GuardDenied:
                # O_EXCL 已创建后若身份核验失败，只清理同一 inode 的残留文件。
                self._cleanup_created_file(parent_fd, parts[-1], fd, info)
                raise
            except OSError as exc:
                self._cleanup_created_file(parent_fd, parts[-1], fd, info)
                event = self._deny_event(info, "WRITE_FAILED")
                raise GuardDenied("WRITE_FAILED", event) from exc
        finally:
            os.close(fd)
            os.fsync(parent_fd)
            os.close(parent_fd)
        return dest

    def append_bytes(self, requested: Path, data: bytes) -> Path:
        """append-only 追加；仍须通过路径隔离检查。"""
        if not self._writing_deny_log:
            self._assert_root_still_safe()
        info = self.check_write(requested, allow_existing=True)
        dest = Path(info["realpath"])
        if self.inject_before_open:
            self.inject_before_open(dest)
        self._revalidate(requested, dest)
        self._assert_root_still_safe()
        parts = self._rel_parts(requested)
        parent_fd = self._ensure_parent_dirfd(parts)
        flags = os.O_CREAT | os.O_WRONLY | os.O_APPEND
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            if not self._writing_deny_log:
                self._assert_root_still_safe()
            fd = os.open(parts[-1], flags, 0o644, dir_fd=parent_fd)
        except GuardDenied:
            os.close(parent_fd)
            raise
        except OSError as exc:
            os.close(parent_fd)
            event = self._deny_event(info, "TOCTOU_PATH_CHANGED")
            raise GuardDenied("TOCTOU_PATH_CHANGED", event) from exc
        try:
            try:
                self._run_inject(self.inject_after_open, fd)
                if self.inject_after_open:
                    self.inject_after_open = None
                self._recheck_mutation_boundary(fd)
                self._write_all(fd, data)
                self._fsync_fd(fd)
                self._recheck_mutation_boundary(fd)
            except GuardDenied:
                raise
            except OSError as exc:
                event = self._deny_event(info, "WRITE_FAILED")
                raise GuardDenied("WRITE_FAILED", event) from exc
            finally:
                os.close(fd)
        finally:
            os.close(parent_fd)
        return dest

    def read_bytes(self, requested: Path) -> bytes:
        """通过目录 fd 读取 capture 根内文件，保证读取对象与打开对象一致。"""
        self._assert_root_still_safe()
        info = self.check_write(requested, allow_existing=True)
        dest = Path(info["realpath"])
        if self.inject_before_read:
            self.inject_before_read(dest)
        self._revalidate(requested, dest)
        self._assert_root_still_safe()
        parts = self._rel_parts(requested)
        parent_fd = self._ensure_parent_dirfd(parts)
        flags = os.O_RDONLY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(parts[-1], flags, dir_fd=parent_fd)
            try:
                self._assert_under_root_fd(fd)
                chunks = []
                while True:
                    block = os.read(fd, 1024 * 1024)
                    if not block:
                        break
                    chunks.append(block)
                return b"".join(chunks)
            finally:
                os.close(fd)
        except GuardDenied:
            raise
        except OSError as exc:
            event = self._deny_event(info, "TOCTOU_PATH_CHANGED")
            raise GuardDenied("TOCTOU_PATH_CHANGED", event) from exc
        finally:
            os.close(parent_fd)

    def exists_nofollow(self, requested: Path) -> bool:
        """不跟随符号链接判断文件是否存在。枚举/存在性检查不得 mkdir。"""
        self._assert_root_still_safe()
        try:
            parts = self._rel_parts(requested)
        except Exception:
            return False
        parent = self.capture_root if len(parts) == 1 else self.capture_root.joinpath(*parts[:-1])
        parent_fd = self._open_existing_dirfd(parent)
        if parent_fd is None:
            return False
        try:
            os.stat(parts[-1], dir_fd=parent_fd, follow_symlinks=False)
            return True
        except FileNotFoundError:
            return False
        finally:
            os.close(parent_fd)

    def write_state_bytes(self, requested: Path, data: bytes) -> Path:
        """仅允许更新 capture 根内的状态文件，不得用于 raw/manifest。"""
        self._assert_root_still_safe()
        info = self.check_write(requested, allow_existing=True)
        dest = Path(info["realpath"])
        if dest.name != "state.json":
            raise GuardDenied("STATE_WRITE_RESTRICTED", self._deny_event(info, "OUTSIDE_CAPTURE_ROOT"))
        tmp = dest.with_name(dest.name + f".tmp.{os.getpid()}")
        if self.exists_nofollow(tmp):
            # 残留 state tmp 必须经 Guard 删除，禁止直接旁路 unlink。
            self.unlink_tmp(tmp)
        self.write_new_bytes(tmp, data)
        replaced = False
        try:
            if self.inject_before_replace:
                self.inject_before_replace(dest)
            self._revalidate(tmp, Path(self.inspect(tmp)["realpath"]))
            self._assert_root_still_safe()
            parts_tmp = self._rel_parts(tmp)
            parts_dest = self._rel_parts(dest)
            parent_fd = self._ensure_parent_dirfd(parts_tmp)
            try:
                self._recheck_mutation_boundary(parent_fd)
                # 原子替换必须相对同一已核验目录 fd，禁止按可变路径直接 replace。
                os.replace(parts_tmp[-1], parts_dest[-1], src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
                replaced = True
                # 替换后立刻复核。若窗口内根已移动，后续不得继续写，残留由调用方按实际文件系统记录。
                self._recheck_mutation_boundary(parent_fd)
                self._fsync_fd(parent_fd)
                self._recheck_mutation_boundary(parent_fd)
            finally:
                os.close(parent_fd)
            # 替换后再打开目标 fd 核验身份。
            verify_fd_parent = self._ensure_parent_dirfd(parts_dest)
            try:
                flags = os.O_RDONLY
                if hasattr(os, "O_NOFOLLOW"):
                    flags |= os.O_NOFOLLOW
                fd = os.open(parts_dest[-1], flags, dir_fd=verify_fd_parent)
                try:
                    self._assert_under_root_fd(fd)
                finally:
                    os.close(fd)
            finally:
                os.close(verify_fd_parent)
            return dest
        except Exception:
            if not replaced and self.capture_root_fd is not None:
                # 替换未完成时只删除本次 tmp 目录项，不新建文件；根已移动时仍绑定同一 inode。
                fd = os.dup(self.capture_root_fd)
                try:
                    os.unlink(tmp.name, dir_fd=fd)
                except Exception:
                    pass
                finally:
                    os.close(fd)
            raise

    def unlink_tmp(self, requested: Path) -> None:
        """仅允许删除 capture 根内、文件名含 .tmp. 的临时文件。"""
        self._assert_root_still_safe()
        info = self.check_write(requested, allow_existing=True)
        dest = Path(info["realpath"])
        if ".tmp." not in dest.name:
            raise GuardDenied("TMP_UNLINK_RESTRICTED", self._deny_event(info, "OUTSIDE_CAPTURE_ROOT"))
        if self.inject_before_unlink:
            self.inject_before_unlink(dest)
        self._revalidate(requested, dest)
        self._assert_root_still_safe()
        parts = self._rel_parts(requested)
        parent_fd = self._ensure_parent_dirfd(parts)
        try:
            self._recheck_mutation_boundary(parent_fd)
            try:
                os.unlink(parts[-1], dir_fd=parent_fd)
            except FileNotFoundError:
                return
            self._recheck_mutation_boundary(parent_fd)
        finally:
            os.close(parent_fd)

    def unlink_probe(self, requested: Path) -> None:
        """仅允许删除 capture 根内 health 探测文件。"""
        self._assert_root_still_safe()
        info = self.check_write(requested, allow_existing=True)
        dest = Path(info["realpath"])
        if dest.parent.name != "health" or not dest.name.startswith("probe_"):
            raise GuardDenied("PROBE_UNLINK_RESTRICTED", self._deny_event(info, "OUTSIDE_CAPTURE_ROOT"))
        self.unlink_tmp(requested)

    def probe_writable(self) -> bool:
        """对 capture 根做本地可写探测；失败返回 False，不抛到保护区。"""
        probe = self.capture_root / "health" / f"probe_{os.getpid()}.tmp.probe"
        try:
            self.write_new_bytes(probe, b"ok")
            self.unlink_tmp(probe)
            return True
        except Exception:
            return False

    def _append_guarded_log(self, requested: Path, data: bytes) -> None:
        """Guard 内部追加日志；失败只保留内存事件，避免递归写 deny。"""
        if self._writing_deny_log:
            return
        self._writing_deny_log = True
        try:
            self.append_bytes(requested, data)
        except Exception:
            # 日志落盘失败不得改写保护区，也不得再次触发 deny 写盘。
            return
        finally:
            self._writing_deny_log = False
