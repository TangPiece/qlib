# DataWarehouse_Reorg_Phase3_ReadOnly_Acceptance_v1 冻结规格

状态：只制定执行规格，不执行验收，不写盘。  
Paper=NO，Live=NO，Forward 不改。  
DISK_WRITE=NOT_AUTHORIZED  
PHASE3_EXECUTION_AUTHORIZED=false

## 前置事实

- Phase 1 规格已接受
- Phase 2 纯迁移已 COMMITTED，ChatGPT 判定 PASS
- 购买仓 47585 文件、32838470782 字节已复制；原件保留
- 旧路径已切到别名；研究脚本未改
- increment 非隐藏文件 0；backup 文件 0
- 399101 日频 PIT 仍为既有 FAIL
- 勿重跑 Phase 2 迁移，勿重跑已完成审计

## 本包范围

Phase 3 只做两件事的规格，不在本轮执行：

A. 新仓库只读验收  
B. Registry 完善方案

本轮禁止：

- 改购买仓、新分层目录、别名、归档原件
- 改 `registry/` 现有文件
- 增量更新
- ETF 物理去重
- GitHub 备份
- 重算 Qlib bin
- 修改研究脚本
- 重跑历史研究
- 回填 399101 或其他 PIT
- 修改 Forward

即使后续执行 Phase 3，默认产物先落在本包目录。写入数据仓 `registry/` 属于另一次写盘授权，不包含在本规格起草中。

## A. 只读验收必须覆盖

1. 新旧路径映射：以 Phase 2 实际别名记录为准，并对照当前磁盘别名
2. 数据集目录与实际文件对应
3. 行数、字段、时间覆盖
4. 数据来源，以及 raw / base / increment / derived / archive 属性
5. PIT 资格与数据质量状态
6. 不可用数据登记
7. 旧路径兼容性现状

判定时必须分开写：

- 数据存在，不等于数据完整
- 数据最新，不等于 PIT 合格
- 文件可读取，不等于可用于回测
- 派生数据，不等于原始数据
- 历史成分数据，不等于完整历史可得性数据

## B. Registry 完善字段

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

现有 Phase 1 registry 可继承，但不得把缺失字段静默补成“完整”或“PIT 合格”。缺证据标不可验证。

## 已知待验收差异

当前数据仓 registry 仍是 Phase 1 复制件。其中 `path_aliases.json` 仍记录 Phase 1 计划目标，与 Phase 2 实际别名不完全相同。至少包括：

- `security_master` 计划目标与实际目标不同
- `name_changes` 计划目标与实际目标不同
- `fundamental_staging/fund_cn/statements` 计划目标与实际目标不同
- 集合竞价计划为单一路径，实际为组合别名：parquet 与按日 CSV 分置

Phase 3 若获执行授权，必须把“计划映射 / 实际别名 / 磁盘现状”三列分开验收，不得在未授权时改 registry。

当前 `datasets.json` 只有部分数据集的 id、target、purchased_end，尚未覆盖上述完整字段。

## Gate

- P3-G01 前置冻结：Phase 2 仍为 COMMITTED，Forward 90 文件不变
- P3-G02 只读：验收期间数据仓与 registry 零修改
- P3-G03 映射对账：计划映射、实际别名、磁盘现状分列
- P3-G04 路径与文件：每个登记数据集能对应到实际文件或明确缺失
- P3-G05 覆盖与结构：行数、字段、起止日期按数据集记录
- P3-G06 来源与分层：source 与 data_layer 分开
- P3-G07 PIT 与质量：只登记既有结论，不回填、不改判
- P3-G08 不可用清单：继承并复核，不估算
- P3-G09 旧路径兼容：37 个硬编码读取路径仍可打开
- P3-G10 Registry 方案完整：每个数据集具备规定字段；缺证据标不可验证
- P3-G11 范围隔离：不增量、不去重、不备份、不重算 bin、不改研究脚本
- P3-G12 Forward 90 文件哈希不变

硬闸门：P3-G01、P3-G02、P3-G07、P3-G11、P3-G12。

未获执行授权前，以上验收与 registry 写入全部不启动。
