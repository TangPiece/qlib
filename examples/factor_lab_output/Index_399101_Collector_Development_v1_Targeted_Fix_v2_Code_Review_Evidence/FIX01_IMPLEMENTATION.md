# FIX-01 实现说明及调用链

## 实现

- 初始化仍先检查规范化路径与真实路径，失败只记内存事件。
- 初始化成功后打开 capture 根目录 fd，并用 F_GETPATH 核验。
- 写入、追加、读取、删除、状态替换均从 capture 根 fd 逐级 `open(..., dir_fd=)`，目录打开带 `O_DIRECTORY|O_NOFOLLOW`。
- 文件打开带 `O_NOFOLLOW`；新建带 `O_EXCL`。
- F_GETPATH 失败或返回空路径时拒绝，错误码 `FD_PATH_UNVERIFIED`，不再回退 `dest.resolve()` 后继续写。
- `write_state_bytes` 使用同目录 fd 的 `os.replace(..., src_dir_fd, dst_dir_fd)`，替换后再打开目标 fd 核验。
- `unlink_tmp` 使用 `os.unlink(name, dir_fd=parent_fd)`。
- EvidenceWriter 对 tmp/raw/manifest 的读取改为 `guard.read_bytes`，提交最终 raw 使用刚从 Guard fd 读出的字节。

## 调用链

Collector / EvidenceWriter / StateStore / Alerter / AuditExporter / TransactionStore  
→ IsolationGuard.write_new_bytes / append_bytes / read_bytes / write_state_bytes / unlink_tmp  
→ 目录 fd 相对路径操作 + F_GETPATH

## 仍存在的操作系统级限制

- 目录 fd 打开后，到相对路径 open 之间仍可能被同权限进程干扰；本实现缩小窗口，不宣称绝对消除所有竞态。
- `mkdir` 初始化 capture 根仍使用路径 `Path.mkdir`，随后立即用目录 fd 复核。
- F_GETPATH 失败时若文件已被 `O_EXCL` 创建，可能留下空文件；写入不会继续。
- macOS 以外平台未在本轮验证。
