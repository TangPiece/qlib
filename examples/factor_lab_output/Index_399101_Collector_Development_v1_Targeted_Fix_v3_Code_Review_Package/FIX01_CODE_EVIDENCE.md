# FIX-01 只读代码证据

本文件只陈述当前 isolation_guard.py 与调用方实现。本包未改源码、未改测试、未重跑测试。

## 根目录身份与保护区判定

1. 初始化仍先 `inspect`：规范化路径与 realpath。`_is_protected` 使用 `Path.resolve()` 后的真实路径，同时比较 canonical 与 realpath。
2. 初始化成功后打开根目录 fd，记录 `st_dev` / `st_ino`，再调用 `_assert_root_still_safe`。
3. `_assert_root_still_safe`（isolation_guard.py 217-232）：
   - `fstat` 复核根 fd 的 dev/ino，变化则 `ROOT_IDENTITY_CHANGED`
   - `F_GETPATH` 读取根 fd 当前真实路径
   - 该真实路径落入保护区则 `ROOT_MOVED_TO_PROTECTED`
   - 若只是重命名到非保护区，更新记录路径，后续相对操作仍绑定同一 inode
4. 写、追加、读、`exists_nofollow`、`listdir_nofollow`、state replace、tmp unlink 入口先调用 `_assert_root_still_safe`。deny 日志追加时 `_writing_deny_log=True`，跳过该复核以免递归。
5. `unlink_probe` 本身不先调用 `_assert_root_still_safe`，随后走 `unlink_tmp`，后者会复核。

保护区判定基于 F_GETPATH 得到的当前真实路径，再 `Path.resolve()`，不是仅比较初始化时的路径字符串。初始化阶段的身份检查仍依赖 `inspect` / `Path.resolve()`。

## 文件操作入口

| 操作 | 根身份复核 | 相对目录 fd | F_GETPATH |
|---|---|---|---|
| 新建写入 | 是 | 是，O_EXCL\|O_NOFOLLOW | 打开后 |
| 追加 | 是 | 是，O_APPEND\|O_NOFOLLOW | 打开后 |
| 读取 | 是 | 是，O_NOFOLLOW | 打开后 |
| 存在性 | 是 | 是 | 否。`exists_nofollow` 走 `_ensure_parent_dirfd`，缺失父目录时会 mkdir |
| 枚举 | 是 | 是，`_open_existing_dirfd`，缺失返回空列表，不 mkdir | 每级打开后 |
| state 替换 | 是 | 同一 parent_fd 上 replace | replace 后再打开 dest |
| unlink tmp | 是 | 相对 parent_fd | parent_fd 核验 |

`_fd_path`：注入失败或 fcntl 异常或空路径时抛 `FD_PATH_UNVERIFIED`，没有 `dest.resolve()` 回退。

## O_EXCL 后残留清理

`write_new_bytes` 在 O_EXCL 创建后若 `_assert_under_root_fd` 或写入失败，调用 `_cleanup_created_file`。仅当目录项仍是同一 inode 才 unlink。inode 不匹配或 unlink 失败则不删，并尝试写 `audit/unsafe_residual_*.json`。

## 枚举

- `TransactionStore.list_capture_ids` → `Guard.listdir_nofollow`
- `EvidenceWriter.detect_incomplete` / `_list_names` → `Guard.listdir_nofollow`
- 目录项为符号链接则 `SYMLINK_ESCAPE`
- 仍存在 Path 读取：`audit_exporter.py` 的 `out.exists()` / `audit.glob`；测试断言侧的 Path.exists/iterdir/glob。这些不在本次 list_capture_ids / detect_incomplete 修复范围内。

## 历史测试对应

| 编号 | 历史结果要点 | 覆盖边界 |
|---|---|---|
| V3-01-01 | denied=True, reason=PROTECTED_PATH, created=False | 初始化拒绝 |
| V3-01-02 | write/append/read/replace/unlink 均为 ROOT_MOVED_TO_PROTECTED；n_leftover=0 | 根目录 rename 进 extra_protected。通过条件只要求五项均为该原因。leftover 检查是 `moved.glob("*")` 非递归，不统计子目录。未测根目录被替换成另一 inode |
| V3-01-03 | FD_PATH_UNVERIFIED，leftover=false，cleaned=true | O_EXCL 后文件 fd 的 F_GETPATH 失败并清理同一 inode |
| V3-01-04 | SYMLINK_ESCAPE | Guard 枚举遇符号链接 |
| V3-01-05 | denied=True, registry_same=True | list_capture_ids |
| V3-01-06 | denied=True | detect_incomplete |
| V3-01-07 | 写入读回成功 | 正常路径 |
| V3-01-08 | Registry 哈希不变 | 不证明所有拒绝路径 |

本包未重跑。原始记录复制自 Targeted Fix v3 的 TEST_REPORT_TARGETED_FIX_V3.json / TEST_RUN.log。

## 剩余竞态与平台限制

- 根身份复核与随后相对打开/写入之间仍有窗口，不宣称零竞态。
- F_GETPATH=50 为 macOS/BSD 接口。
- `_revalidate` / `_rel_parts` 仍再次走 Path.inspect。
- `exists_nofollow` 可能 mkdir 缺失父目录。
- PROCESS_LEVEL_RECOVERY 仍 NOT_VERIFIED。
