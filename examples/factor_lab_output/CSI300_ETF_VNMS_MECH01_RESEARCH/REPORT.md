# CSI300_ETF_VNMS_MECH01_RESEARCH

## 包性质
- 独立 VNMS 研究协议已冻结
- ChatGPT 裁决：PROTOCOL_FREEZE_ACCEPTED；BACKTEST_NOT_AUTHORIZED
- 历史回测未授权，未执行
- Paper=NO；Live=NO；Forward 未改
- 评估窗 2015-01-05~2026-12-11 只作历史评估，不是独立 OOS
- MECH-04 失败结果保持冻结，未重跑、未改写

## 本轮交付
- 研究协议、指标定义、信号状态机、买卖与再入场规则
- 无前视约束：波动率截至 T-1
- 对照组：B0 / C1 / M0 / M1，另预注册同买点诊断对照 C0
- Gate 与停止条件
- 执行前检查清单
- 回测授权状态：NO
- 已按审查意见写死：VNMS(T)<VNMS(T-1)<VNMS(T-2)；冷却第 6 日恢复；MA60(T)>=MA60(T-5)；同日双触发只下一笔卖单并保留两个原因

## 未做
- 未计算新净值
- 未给出 M1 年化、回撤或 Gate PASS/FAIL
- 未改参数，未搜窗口

## 关闭包核验
- MECH-04 gate.json sha256 = a9b3205ea2fbfbc81dc71922f7184b8cf33d4a29ffebf2cb222b8773aa171c63
- V1/V2/MA5-MA60/MA_FILTER/MA_DIVERGENCE_SELL 的 gate.json 哈希与既有关闭记录一致
