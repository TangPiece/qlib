# DataWarehouse_Reorg_Phase2_Migration_v1 冻结规格

状态：只制定执行方案，不执行迁移。  
Paper=NO，Live=NO，Forward 不改。  
DISK_WRITE=NOT_AUTHORIZED  
PHASE2_EXECUTION_AUTHORIZED=false

## 范围

本包只覆盖目录迁移方案，不覆盖：

- 增量下载
- ETF 前复权/后复权物理去重
- GitHub 备份
- 重算 Qlib bin
- 修改研究脚本路径
- 修改 Forward / 重跑研究包

## 继承的 Phase 1 事实

- 购买仓 47585 文件，32838470782 字节，已有 SHA256 清单
- 逐文件映射目标唯一
- ETF 复权公式已全历史对账，但三套购买文件都保留
- 399101 日频 PIT 仍为 FAIL
- G09 / G14 仍为 CONDITIONAL，须在真实迁移后验证
- 研究包 67 个；家族标签允许重叠。标签计数合计 94，其中 27 个包有多个标签
- 硬编码研究脚本 37 个
- 当前购买仓仍是旧目录；新分层目录尚不存在
- 可用磁盘约 170.9 GB，大于购买仓体积
- Qlib 引擎日历末日 2026-12-25；引擎路径不改

## 执行顺序

1. 迁移前环境冻结及基线校验
2. 目标目录创建
3. 购买底仓复制，不移动、不删除
4. SHA256 与数据结构对账
5. Qlib 原有读取测试
6. 37 个旧路径兼容测试
7. 67 个研究包数据依赖指纹复核
8. 全部通过后申请独立迁移验收

状态机调整为：PENDING → COPYING → HASH_CHECK → STRUCTURE_CHECK → NEW_PATH_READ_CHECK → ALIAS_SWITCH → LEGACY_PATH_READ_CHECK → RESEARCH_FINGERPRINT_CHECK → COMMITTED。任一失败则 ABORTED。

别名切换只能发生在新路径读取检查通过之后。旧仓必须始终保持原样。回滚只清理本 transaction_id 创建且确认归属的文件，不自动删除整个目标目录。

## Gate

- P2-G01 基线冻结：Forward 90 文件、购买仓哈希、引擎日历、研究指纹与 Phase 1 一致
- P2-G02 只复制不移动删除
- P2-G03 新路径逐文件 SHA256 等于清单
- P2-G04 行数、主键、日期范围、字段、空值、关键数值对账
- P2-G05 Qlib 引擎原路径仍可读，日历仍到 2026-12-25
- P2-G06 37 个旧路径在别名切换后仍可读，且关键哈希不变
- P2-G07 67 个研究包关键文件哈希不变，不重跑、不重训练
- P2-G08 失败可回滚到迁移前旧布局
- P2-G09 本阶段不增量、不去重、不备份
- P2-G10 文件系统：相对路径、权限、符号链接、隐藏文件、大小写、空目录
- P2-G11 空间安全：迁移后剩余空间不低于 100GB
- P2-G12 Forward 90 文件哈希不变

硬闸门：P2-G01、P2-G02、P2-G03、P2-G04、P2-G08、P2-G12。  
对账唯一依据是 Phase 1 逐文件 manifest。当前隐藏文件仅 12 个 `.DS_Store`；符号链接 0；大小写冲突 0；空目录 94。源与目标位于同一文件系统。

未获写盘授权前，以上执行步骤全部不启动。
