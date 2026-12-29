【Cursor 执行完成回传】Rolling21D_VolPrice_Training_Protocol_Freeze_v1（冻结落盘）

状态：TRAINING_PROTOCOL_FREEZE_APPROVED = TRUE / TRAINING_AUTHORIZATION = FALSE
冻结版本：Final_Protocol_Clarification_v1。
本轮只做冻结记录：没有实例化或运行任何模型，没有启动 qrun，没有生成训练实验记录，没有在真实数据上计算 IC 或 Rank IC，也没有执行 OOS 评价。
Paper=NO，Live=NO；EP Forward 未改（90 个文件执行前后 SHA256 逐个一致）。生产数据库、页面和采集器都没有改动。

一、冻结清单
- 已生成冻结清单，共 19 个文件，逐个记录了 sha256：
  - 训练协议正文；
  - 评价代码；
  - 研究模型子类代码；
  - OOS 评价参照；
  - 实验 A、B 的 dataset 配置；
  - 最终规格文档和实验 B 架构文档；
  - 11 份 qrun 配置：A_Ridge 1 份，A_LightGBM seed 0–4 共 5 份，B_LSTM seed 0–4 共 5 份。
- 清单另外记录了 12 个 Qlib 原生依赖源码的 sha256，以及库版本：lightgbm 4.7.0，torch 2.14.1，sklearn 1.9.1。
- 冻结清单本身的 sha256 前缀是 ab996c6f；训练协议正文的 sha256 前缀是 6486011b。

二、一致性检查（全部 PASS）
- 清单与上一轮回传时的指纹逐项一致；
- 评价代码的 sha256 前缀为 fc099797，OOS 评价参照为 4f8bdc4b，Qlib commit 为 f4700caf，三者都与冻结裁决一致；
- 12 个原生源码相对该 commit 没有改动；
- qrun 配置共 11 份。

三、变更控制
- 冻结后的校验方式：任何训练开始前，先对冻结清单做 sha256 校验；只要有一个文件的 sha256 发生变化，就判定协议已被改动。
- 冻结之后，以下内容都不得自行修改：
  - 特征、标签、数据集及过滤规则；
  - 模型架构和超参数；
  - 随机种子；
  - 训练轮数和早停规则；
  - OOS 评价口径和 A/B 判定条件；
  - Newey-West 的 lag；
  - 非重叠 Rank IC 的定义。
- 发现工程错误或配置错误时，必须先提交变更说明，经独立审查后才能修改；不得以 OOS 表现为由修改协议。

四、阶段状态
| 阶段 | 状态 |
|---|---|
| 数据准备与核验 | PASS |
| 实验 A 架构 | PASS |
| 实验 B 架构 | PASS |
| 数据对账 | PASS |
| 训练协议修订 | PASS |
| 最终协议冻结 | APPROVED，已落盘 |
| 训练授权 | NOT AUTHORIZED |
| Alpha 评价 | NOT STARTED |
| 增量价值评价 | NOT STARTED |
| Portfolio | NOT AUTHORIZED |
| Trading | NOT AUTHORIZED |
| Paper / Live | NO |

五、写入最终研究报告的研究限制
1. 外部公司行为未核验（UNVERIFIED），标签只能称为 Adjusted_Return_Internal_Consistent。
2. 外部停牌清单未核验（UNVERIFIED）。
3. LightGBM 的行采样不生效；不在看到结果后补加 bagging_freq。
4. OOS 截尾比例：test 段为 7.76%，train 段为 4.82%；不会用 OOS 结果反过来调整过滤规则。
5. 不保证跨平台逐位复现。
