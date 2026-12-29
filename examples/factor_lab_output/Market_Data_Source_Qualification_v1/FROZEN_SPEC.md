# Market_Data_Source_Qualification_v1 冻结规格

授权来源：ChatGPT「【执行授权】Market_Data_Source_Qualification_v1」。  
授权级别：READ_ONLY_SOURCE_QUALIFICATION_ONLY。

Paper=NO，Live=NO，Forward 不改。  
真实 API 请求：禁止。  
真实数据下载 / 采集：禁止。  
Collector Runtime：NOT_AUTHORIZED。  
Webhook：禁止发送。

## 允许

- 建立本审查包
- 读取现有本地数据、Registry、目录、字段定义和已有审计材料
- 查阅公开的官方数据源文档、接口说明、服务条款、收费说明
- 对候选源做历史覆盖、版本还原、时间戳、更新能力、费用和授权条件分析

## 不允许

- 真实 API 请求、真实数据下载或任何数据采集
- 修改采集器或现有代码
- 写入 Registry、DataWarehouse、Qlib、Forward
- 安装 Scheduler 或启动 Runtime
- 发送 Webhook
- 修改历史数据、补缺口或覆盖购买数据
- 训练、回测、参数搜索或策略研究

## 审查范围

仅 P0 与行业指数日线：

- P0-A 指数调整事件与历史成分权重
- P0-B 财务公告与修订版本
- P0-C 历史证券状态与事件
- P0-D ETF 净值与份额
- P0-E 行业指数日线

每个数据集分别给出 DATA_ACCESS_QUALIFICATION 与 HISTORICAL_PIT_QUALIFICATION。  
能获取数据不等于满足 PIT。

## 最终状态

SOURCE_QUALIFICATION_COMPLETED_PENDING_INDEPENDENT_REVIEW
