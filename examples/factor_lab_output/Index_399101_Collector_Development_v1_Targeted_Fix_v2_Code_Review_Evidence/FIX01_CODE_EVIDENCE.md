# FIX-01 只读代码证据

本文件只陈述 isolation_guard.py 与调用方当前实现。本包未改代码、未重跑测试。

## 初始化与保护区身份

1. `__init__` 只 inspect，不先 mkdir。`_root_deny_reason` 检查 `..`、realpath/canonical 是否落入 protected_roots、符号链接逃逸。
2. 失败只记内存 deny，`persisted=False`，不向保护区写日志。
3. `inject_before_mkdir` 后再次 inspect 与 deny 检查，然后 `mkdir(parents=True, exist_ok=True)`。
4. mkdir 后再 inspect，然后 `_open_dirfd_abs(self.capture_root)`，用绝对路径打开目录 fd，随后 `_assert_dirfd_matches_root`。
5. 初始化身份检查仍依赖 Path.resolve / realpath，不是 dirfd。dirfd 在身份通过之后才建立。

## 文件操作入口

| 操作 | 调用链 | 相对目录 fd | F_GETPATH |
|---|---|---|---|
| 新建写入 | check_write → inject_before_open → _revalidate → _rel_parts → _ensure_parent_dirfd → os.open(name, O_CREAT\|O_EXCL\|O_WRONLY\|O_NOFOLLOW, dir_fd=parent_fd) → _assert_under_root_fd → write → fsync | 是 | 打开后 |
| 追加 | 同上，flags=O_CREAT\|O_WRONLY\|O_APPEND\|O_NOFOLLOW | 是 | 打开后 |
| 读取 | check_write → inject_before_read → _revalidate → parent_fd → os.open(O_RDONLY\|O_NOFOLLOW, dir_fd) → _assert_under_root_fd → read | 是 | 打开后 |
| 存在性 | _rel_parts → parent_fd → os.stat(..., follow_symlinks=False) | 是 | 否 |
| 子目录打开/创建 | 从 dup(capture_root_fd) 起，逐级 os.open(name, O_DIRECTORY\|O_NOFOLLOW, dir_fd)；缺失则 os.mkdir(name, dir_fd) 再 open | 是 | 每级打开后 |
| state 替换 | write_new_bytes(tmp) → inject_before_replace → _revalidate(tmp) → os.replace(tmp_name, dest_name, src_dir_fd=parent_fd, dst_dir_fd=parent_fd) → 再 open dest fd 核验 | 是 | replace 后打开 dest 时 |
| unlink tmp | check_write → inject_before_unlink → _revalidate → os.unlink(name, dir_fd=parent_fd) | 是 | parent_fd 核验；被删对象本身不再 F_GETPATH |
| deny 日志 | _append_guarded_log → append_bytes | 是 | 同追加 |

`_fd_path`：`inject_fgetpath_fail` 或 fcntl 异常或空路径时抛 `FD_PATH_UNVERIFIED`，没有 `dest.resolve()` 回退。

## 对审查问题的代码事实

- 初始化如何证明 capture 根不属于保护区：靠 inspect + `_is_protected(realpath/canonical)`。通过后才 mkdir 和打开根 fd。
- FD 是否固定实际操作目录：初始化成功后，后续相对操作从 `capture_root_fd` 出发。根目录本身打开仍用绝对路径。`_rel_parts` / `_revalidate` 仍再次走 Path.inspect。
- 子目录符号链接：目录打开带 O_NOFOLLOW。mkdir 与随后 open 之间仍有窗口。
- replace 源和目标：同一 parent_fd 上按文件名 replace，不按可变绝对路径 replace。
- unlink：相对 parent_fd 按文件名 unlink。
- 目录重命名/替换后：已打开的 capture_root_fd 仍指向原 inode；新路径对象不会自动成为操作目录。本轮没有“根目录被移入保护区后继续写”的测试。
- F_GETPATH 失败留下的空文件：`write_new_bytes` 先 O_EXCL 创建，再 `_assert_under_root_fd`。若此时 F_GETPATH 失败，空文件可能残留，代码没有专门隔离或清理该空文件的分支。`exists_nofollow` / recover 也没有把“空文件且无事务记录”单列为处理对象。

## 未贯穿 Guard 的读取/枚举

以下仍直接使用 Path.exists / glob / iterdir，不经过 dirfd：

- `transaction_store.py`：`path.exists()`、`directory.glob("*.jsonl")`
- `evidence_writer.py`：`raw_dir.exists()`、`iterdir()`、`glob`
- `state_store.py`：`self.path.exists()`，读取本身走 Guard.read_bytes
- `collector.py`：`audit.exists()`

这些是存在性/枚举，不是写入入口。

## 历史测试对应

| 编号 | 代码位置 | 历史结果要点 |
|---|---|---|
| V2-01-01 | IsolationGuard 落入保护区根 | denied=True, reason=PROTECTED_PATH, created=False |
| V2-01-02 | inject_before_mkdir 替换父目录 | denied=True, reason=PROTECTED_PATH |
| V2-01-03 | inject_before_open 换成指向 Registry 的符号链接 | denied=True, reason=TOCTOU_PATH_CHANGED |
| V2-01-04 | inject_fgetpath_fail | denied=True, reason=FD_PATH_UNVERIFIED, exists=False。因 inject 在 `_ensure_parent_dirfd` 的根 fd 核验就会失败，该测试未覆盖 O_EXCL 之后才 F_GETPATH 失败的空文件残留 |
| V2-01-05 | inject_before_replace 把 state.json 换成 Registry 符号链接 | denied=False, reason=None, registry_same=True。通过条件是 Registry 哈希不变，不是必须拒绝 |
| V2-01-06 | inject_before_unlink 路径替换 | denied=True, reason=TOCTOU_PATH_CHANGED, registry_same=True |
| V2-01-07 | inject_before_read 路径替换 | denied=True, reason=TOCTOU_PATH_CHANGED |
| V2-01-08 | inject_dirfd_mismatch | denied=True, reason=DIRFD_TARGET_MISMATCH。该注入发生在文件 fd 打开后的 `_assert_under_root_fd`，测试未检查空文件是否残留 |
| V2-01-09 | Registry 哈希前后 | 不变 |
| V2-01-10 | 独立目录写入读回 | ok=True |

原始日志：本包复制的 TEST_REPORT_TARGETED_FIX_V2.json / TEST_RUN.log。本包未重跑。

## 结论边界

dirfd 缩小了路径替换窗口，F_GETPATH 失败不再回退继续写。  
不宣称操作系统竞态为零。  
V2-01-05 历史结果是 replace 未被拒绝但 Registry 未变。
