# Index_399101_Daily_Capture_Execution_Spec_v1 冻结规格

授权来源：ChatGPT「【执行授权】Index_399101_Daily_Capture_Execution_Spec_v1」。  
任务性质：编制未来日频采集器执行规格，不实施采集。

## 依据

已冻结协议：`Index_399101_Future_Daily_PIT_Capture_Readiness_v1.1`  
本包不得修改 v1.1 冻结协议。

## 目标

把已冻结的 PIT 采集协议转化为可供后续独立审批的采集器执行规格、观察窗口和运行验收标准。

## 本包允许

- 编制 Execution Spec 正文
- 编制采集任务状态机
- 编制数据目录与文件命名规范
- 编制 A1–A6 验收矩阵
- 编制故障处理矩阵
- 编制资源与运行成本估算
- 编制与 v1.1 的差异清单
- 输出文档 SHA256
- 列出未授权事项

## 严格禁止

- 启动采集器
- 实际请求接口或抓取新数据
- 下载或增量更新数据
- 修改 Registry
- 修改数据文件
- 修改 Qlib bin、研究脚本或既有研究包
- 修改 v1.1 冻结协议
- 修改 Forward
- 重跑历史研究、训练或回测
- 启动 Phase 4
- 自动进入采集器开发或启动阶段

Paper=NO  
Live=NO  
Collector=NOT_STARTED  
Registry=UNCHANGED  
Forward=UNTOUCHED  
Phase4=NOT_AUTHORIZED

完成后停止，等待独立评审。
