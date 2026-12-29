# Data_Acquisition_and_Research_Value_Decision_v1 冻结规格

授权级别：`READ_ONLY_DATA_ACQUISITION_AND_RESEARCH_VALUE_DECISION_ONLY`

## 目标

以具体研究用途为决策单位，评估既有数据资产与已完成审计中的数据缺口：研究依赖、PIT 必要性、非 PIT 可用范围、采购能否真正解决缺口，以及采购优先级。

## 证据来源

- 引用既有审计：`Market_Data_Collection_Platform_Scope_Review_v1`、`Market_Data_Source_Qualification_v1`、`Market_Data_Source_Evidence_Gap_Closure_v1`，以及既有研究包的报告与脚本。
- 只读检查本地既有数据，用于确认研究依赖和数据口径。
- 不重跑上述审计，不重跑 399101 探测或评审，不继续搜索新的外部数据源。

## 数据集（24 项）

A 类：指数历史成分；399101 历史成分（单独列示）；指数历史权重；指数调整公告、公布日和生效日；财报首次披露版本；财报更正、修订及版本链；历史 ST 状态；停牌、复牌历史；历史股本及证券状态；退市及证券生命周期事件。

B 类：ETF 历史 NAV；ETF 历史份额；ETF 复权因子；ETF 集合竞价数据；行业历史成分及权重；行业指数日线；股指期货历史结构数据；期权历史结构数据。

C 类：指数日线；ETF 原始 OHLCV；A 股原始 OHLCV；技术指标；部分市场广度指标；其他可由可靠原始数据重算的派生指标。

行业指数日线与行业历史成分及权重分别给出结论。

## 研究项目

必含 12 项：CSI300 历史成分选股研究；指数调整事件与成分变更研究；A 股历史财报选股研究；财报首次披露及修订影响研究；历史 ST 与可交易性研究；停复牌及证券生命周期研究；ETF 规模与产品结构研究；ETF 历史资金流相关研究的可行性边界；行业轮动及行业趋势研究；行业历史成分和权重研究；股指期货与期权市场结构研究；全市场方向、广度和波动观察。

补充 3 项既有研究线：399101 小市值研究；ETF 趋势与轮动研究；个股截面量价方向评分研究。

每条依赖标明对应的既有研究包；没有既有研究包的标为「候选研究用途（无既有研究包）」。

## 判定规则

- `DATA_ACCESS` 与 `HISTORICAL_PIT` 分开记录。
- 官方来源、已观测数据、已验证历史版本、未验证能力分开记录。
- 未知费用、覆盖、合同一律记 `UNKNOWN`，不估算价格，不假设供应商承诺。
- 只有最终快照、缺少可信公布时间和版本链的采购，不能解决 PIT 缺口。
- 非 PIT 描述性用途不能用于历史策略验证，也不能声称无前视偏差。
- ETF 份额变化不直接解释为真实资金流。
- 行业指数日线覆盖不等于完整行业分类历史。

## 优先级枚举

- `P0`：核心研究强依赖，且采购有明确机会解决关键缺口。
- `P1`：研究价值较高，但可以延后，或重要条件尚未确认。
- `P2`：辅助价值；已有替代或当前可用非 PIT 口径。
- `DEFER`：当前证据、成本或用途不足以支持采购。
- `ABANDON`：研究价值有限，或质量/获取方式使继续投入不值得。对已有且可重算的数据，`ABANDON` 仅指放弃新增采购。

优先级不是采购授权，也不是数据资格通过。

## 计数口径

- 数据集数：`purchase_priority_matrix.csv` 行数。
- 研究项目数：`research_dependency_matrix.csv` 中去重的研究项目数。
- 优先级计数：按数据集统计。
- 严格 PIT 数据集数：`pit_requirement_matrix.csv` 中至少有一个用途为 `YES` 的数据集数。
- 非 PIT 可用数据集数：`non_pit_usable_datasets.csv` 行数。
- UNKNOWN 费用/合同数：费用状态为 `UNKNOWN` 的数据集数，以及合同与使用限制以 `UNKNOWN` 开头的数据集数。

## 禁止事项

不联系供应商、不询价、不提交采购申请；不购买数据、不签合同、不产生费用；不调用真实 API、不下载、不采集；不开发、修改或运行 Collector；不修改 Registry、DataWarehouse、Qlib 或其他生产数据；不改 Phase 1 round1；不安装或运行 Scheduler、Collector_Runtime；不发送飞书 webhook；不修改 Forward；不运行回测或训练；Paper=NO；Live=NO。

## 保持不变的既有结论

- 数据源资格 `NOT_PASSED`；历史 PIT `NOT_PASSED`。
- P0-A / P0-B / P0-D `NOT_PIT_QUALIFIED`。
- 399101 日频 PIT `FAIL`；`MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT`。
- 2026-12-14 至 2026-12-25 共 10 个交易日缺口不回补。
- 付费费用、合同和使用限制大多 `UNKNOWN`。
- 本报告不把任何数据集升级为 `QUALIFIED`。

## 验收

- 7 个必需交付物齐全，字段完整且无空值。
- 数据集与研究用途一一对应，不使用「可用于研究」这类笼统表述。
- 保护区指纹前后一致。
- 最终状态：`DECISION_COMPLETED_PENDING_INDEPENDENT_REVIEW`。
