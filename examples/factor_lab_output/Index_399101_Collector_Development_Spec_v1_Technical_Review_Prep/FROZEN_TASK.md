# Index_399101_Collector_Development_Spec_v1_Technical_Review_Prep

任务性质：只读审查准备。不是规格修改，不是采集器开发，不是运行授权。

授权来源：用户「下一步」后，ChatGPT 指令新建本只读审查准备任务。

## 目标

针对上一轮 PASS_WITH_LIMITATIONS 中尚未逐条核验的五项内容，提取现有 Development Spec 原文、设计细节和对应测试计划，供独立技术审查。

## 审查主题

1. Scheduler
2. EvidenceWriter
3. ClockChecker
4. IsolationGuard
5. 测试矩阵 T01–T16

## 本包禁止

- 不修改 Development Spec
- 不创建或修改采集器代码
- 不请求官方接口，不抓取新数据
- 不修改 Registry、index_members、数据文件、Qlib bin 或日历
- 不修改 Forward
- 不启动 Phase 4
- 不重跑已完成的 v1、v1.1、Execution Spec、Phase 3A、Phase 3B 或资格审计
- 不把规格未写明的细节补写成已设计
- 不把未执行测试写成 PASS

## 完成后状态

- Collector_Development=NOT_AUTHORIZED
- Collector=NOT_STARTED
- Collector_Runtime=NOT_AUTHORIZED
- Registry=UNCHANGED
- Forward=UNTOUCHED
- Paper=NO
- Live=NO

完成后停止，等待独立技术审查。即使后续技术评审 PASS，也只代表开发规格审查材料齐备，不代表批准开发。
