# 未解决问题及未授权事项清单

## 本修订已关闭的规格缺口

- Scheduler 状态转移、成功后停请求、重启不重置次数、幂等、漏跑、跨日重置
- `DAY_FAILED` 与 `DAY_ANOMALY` 均计入连续无成功
- EvidenceWriter 的 capture_id 公式、提交顺序、半文件、DUPLICATE
- ClockChecker 的 SYNCED / UNSYNCED / UNKNOWN 及 B 阶段阻断
- IsolationGuard 的规范化、符号链接、全写入口、越权事件
- Validator 增加 `DELAYED` / `DUPLICATE`
- Alerter 正式接口
- 测试矩阵扩展到 T01–T28

## 仍未解决、不得假装已验证

- T01–T28 全部 `NOT_RUN`
- 尚无采集器代码，代码审查未执行
- 时钟检测方法只冻结判定口径，未在本机实测某条命令
- 连续运行稳定性仍为 `NOT_VERIFIED`
- 官方 `publish_time` 仍无证据
- 本地 Qlib 日历末日仍为 `2026-12-25`
- 历史日频 PIT 仍为 FAIL
- 历史月频口径仍为 `MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT`

## 未授权

1. 开发采集器代码
2. 启动采集器或安装定时任务
3. 请求官方或其他成分接口
4. 抓取、下载或增量更新数据
5. 执行 T01–T28
6. 更新 Qlib 交易日历或 Qlib bin
7. 修改 Registry
8. 修改 `index_members` 或任何数据文件
9. 修改现有研究脚本
10. 修改已冻结 v1.1 协议或执行规格
11. 修改原 Development Spec v1 正文
12. 修改 Forward
13. 启动 Phase 4
14. 试运行、60 日观察、A/B/C 评审
15. 将日频 PIT 从 FAIL 改为通过
16. Paper / Live

本修订稿通过评审后，仍需另案授权开发。开发完成也不自动等于试运行授权。
