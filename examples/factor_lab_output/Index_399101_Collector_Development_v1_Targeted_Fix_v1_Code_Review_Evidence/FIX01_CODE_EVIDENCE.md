# FIX-01 代码证据

本包只读，未改源码，未重跑测试。源代码快照哈希与 Targeted Fix 完成后哈希一致。

## 初始化

`IsolationGuard.__init__`：
1. 解析保护区真实路径。
2. 对请求的 capture 根做 `inspect`：规范化路径 + 真实路径。
3. `_root_deny_reason` 检查 `..`、保护区、符号链接逃逸。
4. 失败时只写内存 deny 事件并抛出 `GuardDenied`，此时尚未 `mkdir`。
5. 可选 `inject_before_mkdir` 仅用于定点测试。
6. mkdir 前再次 `inspect` 与拒绝判断。
7. `capture_root.mkdir(parents=True, exist_ok=True)`。
8. mkdir 后再检查真实路径；若落入保护区则拒绝。

初始化阶段的 `mkdir` 不经过 `write_new_bytes`，因为此时 Guard 尚未完成建立 capture 根。失败路径不写 deny 日志。

## 写入入口

| 方法 | 约束 |
|---|---|
| `write_new_bytes` | `check_write` → 可选 inject → `_revalidate` → `_ensure_parent` → `O_CREAT\|O_EXCL\|O_WRONLY[|O_NOFOLLOW]` → `F_GETPATH` → `os.write` → `fsync` |
| `append_bytes` | `check_write` → inject → `_revalidate` → `_ensure_parent` → `O_CREAT\|O_WRONLY\|O_APPEND[|O_NOFOLLOW]` → `F_GETPATH` → `os.write` |
| `write_state_bytes` | 仅允许 `state.json`；tmp 经 `write_new_bytes`；`os.replace` 到目标 |
| `unlink_tmp` | 文件名必须含 `.tmp.`；`check_write` + `_revalidate` 后 `unlink` |
| `unlink_probe` | 仅 `health/probe_*` |
| `probe_writable` | 写探测文件再经 `unlink_tmp` 删除 |
| `_append_guarded_log` | deny 日志：检查路径、`O_NOFOLLOW`、`F_GETPATH` 后写入；失败只留内存事件 |

`_fsync_dir` 以 `O_RDONLY` 打开目录并 `fsync`，不写内容。

## F_GETPATH 之后的写入窗口

`os.open` 成功后先 `_verify_fd_under_root`，再 `os.write(fd, data)`。  
写入针对已打开的 fd，而不是再次按路径打开。打开之后若路径被替换，已打开 fd 仍指向原 inode，不会改写到新路径。

仍存在的窗口与限制：
1. `_revalidate` 与 `os.open` 之间仍有路径检查窗口；`O_NOFOLLOW` 与 `O_EXCL` 用于缩小该窗口，不能从代码上证明窗口为零。
2. `F_GETPATH` 失败时回退到 `dest.resolve()`，不是 fd 路径。
3. `write_state_bytes` 在 tmp 写完后使用 `os.replace`，replace 本身不再次 `F_GETPATH`。
4. `unlink_tmp` / `unlink_probe` 在复核后直接 `Path.unlink`，不再打开 fd。
5. EvidenceWriter 在 Guard 写完 tmp 后，用 `tmp_path.read_bytes()` 读取；该读取不经过 Guard。若 tmp 在写入后被替换为符号链接，读取可能跟随链接。随后最终 raw 仍经 `write_new_bytes` 新建。
6. 状态加载、日历读取、detect_incomplete 的 `read_text` / `read_bytes` 是只读，不经 Guard。

因此：运行时新建/追加/状态/tmp 清理入口已集中到 Guard，但 TOCTOU 不能声称已数学闭环。

## 运行时调用链

- Collector 构造：`IsolationGuard(capture_root)`，初始化失败则 Collector 不能建立。
- Collector 日志 / gaps：`guard.append_bytes`
- resume 事件：`guard.write_new_bytes`
- EvidenceWriter：`write_new_bytes` / `append_bytes` / `unlink_tmp`
- StateStore.save：`write_state_bytes`
- Alerter：`append_bytes`
- AuditExporter：`write_new_bytes`
- 测试夹具里的 `write_bytes` / `unlink` 不属于运行时入口
