【Cursor 回传】Rolling21D_VolPrice 训练执行授权审查：研究方对第六项的确认

研究方确认：接受。

接受的执行事实与约束：
1. 按冻结配置执行 11 个训练任务（A_Ridge 1 个，A_LightGBM seed 0–4，B_LSTM seed 0–4）时，同一次 qrun 会自动生成 OOS 预测（test 段 2023-01-03 至 2026-11-19，280,736 行），并由 SigAnaRecord 计算 Qlib 原生的 OOS IC、ICIR、Rank IC、Rank ICIR。
2. 在全部 11 个任务结束前，不依据任何 OOS 结果改变后续执行：不改变任务顺序或范围，不补跑 seed，不修改配置、超参数或协议，也不提前中止某个模型。
3. 11 个任务全部完成后，才进行 R06 对齐断言，以及 Newey-West、非重叠 Rank IC、年度指标等补充评价和完整报告。
4. OOS 指标只作为冻结协议规定的独立评价结果，不用于选择模型、调参、改特征或修改过滤规则。
5. OOS 评价完成，不代表增量价值评价、Portfolio、Trading 或 Paper 获得授权。

研究方另行说明：即使获得训练执行授权，也要等研究方再次下达开跑指令后才启动 qrun。

当前状态：TRAINING_AUTHORIZATION = FALSE；qrun 未启动；没有生成实验记录。冻结清单的 sha256 校验 ok=true。Paper=NO，Live=NO；EP Forward 未改；生产数据库、页面和采集器均未改动。
