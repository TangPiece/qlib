# Instrument Identity Offline Tests

包：`Earnings_Quality_Prospective_Announcement_Source_Authorization_Decision_v1`  
性质：主体身份映射 **独立设计巩固 + 离线单元测试**  
约束：不接生产因子计算；不建生产写路径；不写公告账本。

## 1. 设计基线

继承上游 Source Identity Readiness：`INSTRUMENT_IDENTITY_MAPPING_DESIGN.md`

本包实现：

| 产物 | 说明 |
|---|---|
| `identity/instrument_identity_map.py` | 内存 append-only 映射：`instrument_identity` / `instrument_code_map` / resolve / IPO / 代码变更 / 退市 / 再上市 / 冲突 |
| `tests/test_instrument_identity_offline.py` | 9 个离线用例 |
| `run_instrument_identity_offline_tests.py` | 可复现运行器 |
| `evidence/instrument_identity_offline_test_results.json` | 机器可读结果 |

## 2. 规则覆盖

| 规则 | 测试 | 结果 |
|---|---|---|
| IPO 后 resolve OK | `test_ipo_resolve_ok` | PASS |
| 上市日前 NOT_FOUND | `test_resolve_before_listing_not_found` | PASS |
| 代码变更保持同一 identity；旧码关闭 | `test_code_change_keeps_same_identity` | PASS |
| 旧码不可解析时禁止盲合并 | `test_code_change_requires_resolvable_old` | PASS |
| 退市保留 identity，关闭有效区间 | `test_delist_preserves_identity` | PASS |
| 再上市未确认 → 新 identity（禁止自动合并） | `test_relist_without_confirmation_creates_new_identity` | PASS |
| 再上市已确认 → 挂回原 identity | `test_relist_with_confirmation_reuses_identity` | PASS |
| 重叠映射 → CONFLICT，resolve 非 OK | `test_overlapping_maps_mark_conflict` | PASS |
| orgId 种子保持 UNVERIFIED | `test_unverified_orgid_seed_not_auto_confirmed` | PASS |

## 3. 运行结果（本轮）

```text
n_tests_run = 9
n_failures = 0
n_errors = 0
was_successful = true
```

复现命令（在本包输出目录）：

```bash
python3 run_instrument_identity_offline_tests.py
```

## 4. 明确未做

- 未建生产映射表 / 未回填历史宇宙  
- 未把 identity 接入因子计算或公告生产入库  
- 未修改历史事件行的 `instrument` 字符串语义以外的生产数据  
