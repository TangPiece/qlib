# R02 根目录移动与 inode 替换的覆盖范围

本包只读。未重跑 V3/V4 测试。下列覆盖以现有测试源码与历史报告为准。

## V4 测试覆盖

| 场景 | V4 测试 | 操作前还是窗口内 | 关键断言 |
|---|---|---|---|
| 根路径 inode 替换 | V4-01-02 | 操作前 | 六类操作均为 ROOT_PATH_FD_MISMATCH；替换目录仅 marker.txt；protected_n=0；原 keep.txt 仍在 |
| audit 文件符号链接 | V4-01-01 | 操作前 | denied=true；Registry 哈希不变；实际 reason=PROTECTED_PATH |
| exists_nofollow 不 mkdir | V4-01-03 | 正常缺失路径 | 返回 False 且未创建目录 |
| 正常写入 | V4-01-04 | 正常 | 写后读回成功 |
| 拒绝后 Registry 不变 | V4-01-05 | 汇总 | Registry 哈希不变 |

## V4 未覆盖

1. 根目录移动到保护区。V4 没有对等的 V3-01-02。
2. 根目录替换成符号链接。
3. 检查通过后、实际打开/写入前的移动或替换。
4. unlink_probe、exists_nofollow、listdir 在“根被移动”场景下的结果。V4-01-02 覆盖了 listdir，但是替换场景，不是移动场景。
5. 打开后、写入完成前的移动。
6. 保护区内是否产生文件：V4-01-02 检查了替换目录和 extra_protected；V4-01-01 只检查 Registry 哈希，没有检查 audit 目录是否新增文件。

## 历史 V3-01-02 限制

tests/run_targeted_fix_v3.py 117-148：
- 覆盖移动后的 write/append/read/replace/unlink
- 未覆盖 listdir
- 通过条件只要求五项原因均为 ROOT_MOVED_TO_PROTECTED
- leftover 被记录，但 `denied_all` 不要求 leftover 为空

## 写入口对照

| 入口 | V4-01-02 替换 | V4 移动 | V4 窗口内移动 |
|---|---|---|---|
| write_new_bytes | 是 | 否 | 否 |
| append_bytes | 是 | 否 | 否 |
| read_bytes | 是 | 否 | 否 |
| listdir_nofollow | 是 | 否 | 否 |
| write_state_bytes / replace | 是 | 否 | 否 |
| unlink_tmp | 是 | 否 | 否 |
| unlink_probe | 否 | 否 | 否 |
| exists_nofollow | 否，仅 V4-01-03 | 否 | 否 |

本项：REVISE。移动与窗口内竞态仍是测试缺口。
