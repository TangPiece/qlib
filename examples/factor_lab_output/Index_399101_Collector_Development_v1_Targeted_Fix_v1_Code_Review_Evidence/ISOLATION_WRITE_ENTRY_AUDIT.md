# IsolationGuard 写入入口审查

## 初始化

| 入口 | 行为 |
|---|---|
| `IsolationGuard.__init__` | 先 `inspect` 规范化路径与真实路径；保护区或符号链接逃逸则拒绝；失败只记内存事件 |
| mkdir 前复核 | 父路径被替换为保护区后拒绝 |
| mkdir 后复核 | 创建结果若落入保护区则拒绝 |

FIX-01-01：capture 根直接位于 Registry 保护区，拒绝，`created=false`。  
FIX-01-02：符号链接指向保护区，拒绝，`PROTECTED_PATH`。  
FIX-01-03：初始化检查后父路径被替换，拒绝，`PROTECTED_PATH`。  
FIX-01-05：上述拒绝后 Registry `datasets.json` 哈希不变。

## 运行时写入入口

| 调用方 | Guard 入口 |
|---|---|
| EvidenceWriter raw/manifest/parsed | `write_new_bytes` |
| EvidenceWriter review_append | `append_bytes` |
| EvidenceWriter tmp 清理 | `unlink_tmp` |
| StateStore | `write_state_bytes` |
| Alerter | `append_bytes` |
| Collector 日志 / gaps / resume | `append_bytes` / `write_new_bytes` |
| AuditExporter | `write_new_bytes` |
| Guard deny 日志 | `_append_guarded_log`（fd + O_NOFOLLOW + F_GETPATH） |
| 可写探测 | `probe_writable` → `write_new_bytes` + `unlink_tmp` |

## TOCTOU

写入路径：
1. `check_write` 解析真实路径；
2. 写入前 `_revalidate`；
3. `O_NOFOLLOW` 打开；
4. 打开后 `F_GETPATH` 核对 fd；
5. 路径变化记 `TOCTOU_PATH_CHANGED`。

FIX-01-04：打开前把目标替换为指向 Registry 的符号链接，写入被拒绝，Registry 哈希不变。  
O_EXCL 仍用于禁止覆盖，但不再作为唯一 TOCTOU 防护。

## 测试夹具旁路

`tests/run_targeted_fix_v1.py` 中的 `write_bytes` / `unlink` 仅用于夹具构造损坏证据与路径替换，不属于采集器运行时写入入口。
