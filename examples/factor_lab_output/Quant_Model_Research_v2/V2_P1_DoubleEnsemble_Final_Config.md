# V2 P1 DoubleEnsemble Final Config（DocAudit 补强）

## 源码语义（核实）

- **epochs=28**：epochs 传入 lgb.train(num_boost_round=self.epochs)，即**每个子模型**的 boosting 轮数，不是三模型合计总轮数。冻结 epochs=28 → 每个子模型最多 28 轮。
- **SR/FS**：子模型 k=0..num_models-1：训练后若非最后一个，用当前 ensemble 损失做 sample_reweight(SR) 与 feature_selection(FS)；最后一个子模型不再更新权重/特征。
- **sample_targets**：sample_targets 长度必须等于 bins_fs(=5)，不是 num_models。FS 将特征按 g_value 切成 bins_fs 箱，第 i 箱抽样比例 sample_targets[i]；与 3 个子模型无一一对应；每个需 FS 的子模型（前 num_models-1 个）都会跑一遍 FS。
- **decay=0.5**：decay=0.5 用于 SR：weight = 1/(decay**k_th * h_avg + 0.1)，k_th 为当前子模型序号（从 1 起）；衰减使后续轮对高 h 箱更敏感。
- **Valid**：fit 强制 prepare(['train','valid'])；每个子模型 lgb.train(valid_sets=[dtrain,dvalid]) 仅记录 evals；early_stopping_rounds=None 时不启用早停，轮数固定为 epochs。Valid 不用于按 Historical OOS/预测年选参。
- **P1-B Valid**：P1-B 每窗 Valid 必须 ⊆ 训练窗且 end < 预测年起点；冻结：V2_Y 的 Valid = 训练窗最后一年（Y-1 年），Fit-Train = 2017..(Y-2)；预测年及之后数据不得进入 Valid/早停。

## 冻结生效参数（摘要）

- num_models=3；每子模型 num_boost_round=epochs=28；early_stopping_rounds=None
- enable_sr=true；enable_fs=true；bins_fs=5；sample_ratios=[0.8,0.7,0.6,0.5,0.4]
- decay=0.5；sub_weights=[1,1,1]；num_threads=1；seed=2026
- 树参：learning_rate=0.05；num_leaves=31；max_depth=-1；colsample_bytree=0.8；subsample=0.8；lambda_l1=0；lambda_l2=1

## 官方 Alpha158 yaml

- 采用其**集成结构**（num_models/epochs/SR/FS/bins/decay/sample_ratios）
- **拒绝**其树参小数与 num_threads=20（历史调参痕迹）
