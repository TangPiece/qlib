# DataWarehouse_Reorg_Phase3_ReadOnly_Acceptance_v1.1 冻结规格

状态：按 CONDITIONAL PASS 补齐后的执行规格。不执行验收，不写 Registry。  
Paper=NO，Live=NO，Forward 不改。  
DISK_WRITE=NOT_AUTHORIZED  
REGISTRY_WRITE=NOT_AUTHORIZED  
PHASE3A_READ_ONLY_EXECUTION=NOT_AUTHORIZED  
PHASE3B_REGISTRY_WRITE=NOT_AUTHORIZED

## 前置事实

- Phase 2 = COMMITTED / PASS
- 不重跑迁移，不重跑已完成审计
- 当前 registry 仍是 Phase 1 复制件，不能直接当作新仓库权威目录索引
- 399101 日频 PIT 仍为 FAIL
- increment / backup 仍为空

## 路径映射原则

Registry 必须以 Phase 2 之后的真实状态为准，不得继续把 Phase 1 计划路径当作最终权威映射。

每条映射至少分三个字段：

- planned_path：Phase 1 原计划路径
- actual_path：Phase 2 后真实物理路径
- legacy_alias：历史脚本使用的兼容路径

同时记录：

- alias_type：directory / file / composite
- resolved_target：别名实际解析目标
- verify_status：未验证 / PASS / FAIL / 不可验证

禁止为了让 Registry 与 Phase 1 计划一致，反向修改已通过验证的目录或别名。

已知必须单列的差异：

- security_master：计划路径与实际别名不一致
- name_changes：计划路径与实际别名不一致
- fund statements：存在旁路，须判定是否属于正式数据层
- 集合竞价：组合别名，须逐项记录 parquet 与按日 CSV 的实际数据源

## 阶段隔离

### Phase 3A：只读验收

允许：

- 扫描新仓库目录和文件
- 核对真实路径及别名
- 核对字段、行数、时间范围
- 检查数据来源和分层
- 复核 PIT 状态与已知限制
- 输出 Registry 差异报告

禁止：

- 修改 datasets.json
- 修改 path_aliases.json
- 创建或更新 Registry
- 修改数据文件、脚本和 Qlib bin

### Phase 3B：Registry 更新

只有 Phase 3A 验收通过，并获得单独授权后，才允许更新 Registry。

更新时必须：

- 保留原始 Registry 快照
- 输出字段级变更清单
- 记录修改前后 SHA256
- 不改变任何数据文件
- 不改变历史研究脚本和 Forward

验收和修改不得混在一个事务里。

## Registry 字段

每个数据集至少登记：

- dataset_id
- dataset_path
- source
- data_layer：raw / base / increment / derived / archive
- purchased_end
- available_end
- update_method
- adjustment_method
- pit_status
- schema_version
- checksum
- limitations

缺证据标不可验证，不得静默补成完整或 PIT 合格。

Registry 是数据资产目录，不是数据资格认证书。

## 数据资格继承

- 399101 日频 PIT 继续 FAIL
- 指数成分与权重继续分开登记
- ETF QFQ / HFQ 保留各自复权版本和 asof 信息
- L2 原始数据缺失，不能宣称日频因子可从本地原始数据重建
- 基金日频因子文件存在，不代表数据完整或 PIT 合格
- 缺失字段继续保持缺失，不补零、不估算

判定时继续分开：

- 数据存在，不等于数据完整
- 数据最新，不等于 PIT 合格
- 文件可读取，不等于可用于回测
- 派生数据，不等于原始数据
- 历史成分数据，不等于完整历史可得性数据

## Gate

Phase 3A 硬闸门：任一失败，不得给出 Phase 3A 总体 PASS。

- P3-G01 Phase 2 COMMITTED 状态及基线确认
- P3-G02 新仓库真实路径与物理文件对应
- P3-G03 Legacy Alias 实际解析验证
- P3-G04 数据集字段、行数、时间覆盖核对
- P3-G05 来源、分层及原始/派生属性核对
- P3-G06 PIT 资格不得自动升级
- P3-G07 不可用数据及缺失字段完整登记
- P3-G08 只读零修改，验收前后指纹一致
- P3-G09 研究脚本与 Qlib 引擎不变
- P3-G10 Forward 90 文件哈希不变
- P3-G11 Phase 4/5/6 范围隔离

本规格起草本身不执行上述闸门。

## 仍禁止

- 增量更新
- ETF 物理去重
- GitHub 备份
- Qlib bin 重算
- 研究脚本修改
- 历史研究重跑
- Forward 修改
- Paper / Live
