# fix_proposal.md（仅方案，未执行）

## 问题

staging `announce.available_time`（≡`publish_time`）对报告期≤2009（及部分更早/个别更晚）系统性晚于真实首发披露窗，根因是东财报表快照 `NOTICE_DATE` 历史语义不可靠（常与 `UPDATE_DATE` 同日或偏晚约一年），而非 Materialization 公式错误。

## 建议修复（需另行授权）

1. **换源**：引入巨潮/交易所/CSMAR 专项「实际披露日期」日历作为 r0 `available_time` SSOT；EM NOTICE 仅作缺失填补且打质量标签。
2. **禁止**把 EM `UPDATE_DATE` 或差错更正日写进 revision=0。
3. **校验闸**：FY lag 中位按年监控；若年报中位 lag>150 或 >365 占比>20% → staging FAIL，禁止进入因子物化。
4. **重建**：换源后重跑 fund_cn announce staging → PIT → 再授权 Materialization（本包不执行）。
5. **明确禁止**：不得用 `publish_time` 直接覆盖/替换证明 `available_time`；不得用报告期替代；不得用未来修订回填历史 as-of。

## 本包未执行任何数据修改
