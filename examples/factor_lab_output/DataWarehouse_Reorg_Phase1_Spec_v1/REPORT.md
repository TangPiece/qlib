# DataWarehouse_Reorg_Phase1_Spec_v1

状态：`PHASE1_SPECIFICATION_READY`  
写盘：未授权，未执行  
Paper=NO，Live=NO，Forward 未改

## 只读盘点

- 购买仓文件 47585 个，合计 32838470782 字节
- 每个文件已记录 SHA256
- ETF 前复权锁定哈希与既有冻结包一致
- `qlib/data` 仍保持购买目录，未出现新分层目录
- 目录清单中的 tick 压缩包当前本地不存在
- L2 raw 为空，日频因子不可从本地 raw 重建

## ChatGPT 指出后已补进规格的约束

- 每个数据集单独记录 `purchased_end`
- 增量分为 normal 与 corrections；历史修订不得覆盖底仓
- ETF 前复权/后复权本轮只重标记权威性，不物理删除
- 指数成分、权重、source_date 分开；缺公布日/available_time 不补造
- 399101 日频 PIT 保持 FAIL
- A股总股本、流通股本、自由流通股本、总市值、流通市值严格分离
- L2 raw 缺失写入 registry
- 旧路径兼容别名；研究脚本本轮不改
- 迁移先复制后校验哈希，失败则只删除新复制文件

## ETF 复权只读对账

- 重叠 3,355,574 行，代码 2,850
- `hfq = raw * adj_factor`，非空行最大绝对误差 0
- `qfq = raw * adj_factor / 该代码最后 adj_factor`，最大绝对误差 2.84e-14
- 独立因子表与日线内嵌因子在 2026-10-23 及以前完全一致
- 2026-10-24 至 2026-12-11 只有日线内嵌因子

## G01-G14

G09、G14 为 CONDITIONAL：映射和研究指纹已建档，但别名读取与迁移后研究资产对账尚未执行。其余规格项为 PASS。G05 中 399101 日频 PIT 仍是数据缺口 FAIL，但不妨碍本规格把该缺口写死。

Phase 2 写盘仍未授权。

## 本轮未做

未迁移、未去重删除、未增量下载、未改 Qlib bin、未 GitHub 备份。

## 评审后补充

- G09 改记 CONDITIONAL
- 迁移增加 transaction_id 与 COMMITTED/ABORTED
- ETF 前复权增加 adjustment_method / factor_version / asof_date / formula_version
- 已建 EP、REGIME、TripleSleeve、Market Direction、Stock_CS、Market Watch 观察面和研究脚本指纹
- 迁移不得触发重训练、回测或 Forward 修改
