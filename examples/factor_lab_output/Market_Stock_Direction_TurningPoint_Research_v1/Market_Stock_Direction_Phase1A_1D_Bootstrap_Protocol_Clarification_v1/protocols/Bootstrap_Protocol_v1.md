# Bootstrap Protocol v1

母项目：`Market_Stock_Direction_TurningPoint_Research_v1`  
执行包：`Market_Stock_Direction_Phase1A_1D_Bootstrap_Protocol_Clarification_v1`  
冻结时点：任何 1A/1D 基线拟合、预测指标计算和执行授权之前。

本文件只冻结置信区间的抽样机制。本包不计算任何预测指标。

## 预先确定的统计方案

区块长度不根据 Validation 或 OOS 上哪种设置更容易通过来选择。

预先规则：

```text
L(H) = H
```

理由：主标签是重叠的 H 日持有收益。相邻信号日的标签窗口共享 H-1 个交易日，预测误差的序列相关尺度由标签期限决定。确认性评价固定 H=21，因此确认性区块长度固定为 21 个连续交易日。

- 确认性：`H=21`，`L=21`
- 描述性：其余 `H ∈ {1,5,10,42,63}` 使用 `L=H`，只报告，不进入主 Gate
- 禁止事后改 L，禁止为 1A 和 1D 使用不同 L

已有资格事实（不在本包重算）：Validation 且 H=21 的市场保留标注日为 464，大于 L=21，circular block bootstrap 可执行。

## 抽样算法

冻结为 **circular block bootstrap**，固定区块长度 L，不使用 moving block，也不使用 stationary bootstrap。

原因：

- moving block 会降低序列两端样本的入选概率
- stationary bootstrap 需要额外的随机区块长度参数
- circular 固定 L 使每个交易日具有相同的边际入选机会，且不再引入第二个长度参数

算法，对长度为 `n` 的有序交易日序列：

1. 令 `n_blocks = ceil(n / L)`
2. 独立均匀抽取 `n_blocks` 个起点 `s ∈ {0,1,...,n-1}`
3. 第 j 个区块为 circular 下标：`(s + 0) mod n, ..., (s + L - 1) mod n`
4. 按抽取顺序拼接，截取前 `n` 个交易日，作为一次重抽样

评价样本必须先完成 Purging，再剔除缺失标签。Bootstrap 只在该评价样本的交易日序列上进行。

## 1A 市场序列

- 抽样单位：信号日
- 每个信号日只有一条市场预测记录
- 按 Validation 保留标注日的时间顺序构造序列
- 抽中某日后，使用该日已冻结的预测概率与标签
- 不得在 bootstrap 内重新拟合 B0–B3

## 1D 个股面板

- 抽样单位仍是信号日，不是股票-日行
- 抽中某一交易日后，必须保留该日全部有效股票
- 禁止把单只股票当作独立样本做 iid bootstrap
- 禁止按股票分别重抽样后再拼接
- D1 与 D2 使用同一套日期抽样机制，但分别独立判定
- 主评价仍按股票-日等权；按日等权只作稳健性报告，其 CI 也必须按交易日区块抽样

同一交易日的股票收益和预测误差存在横截面相关。以交易日为整群抽样，是为了避免把横截面相关误当成独立信息。

## 随机种子与重复次数

- 重复次数：`B = 1000`
- 每个百分位区间：双侧 95%，即 2.5% 与 97.5% 分位数
- 分位数算法：线性插值
- 随机数：`numpy.random.Generator(numpy.random.PCG64(seed))`
- 1A、1D-D1、1D-D2 各自独立初始化生成器
- 确认性种子：`seed = 21`
- 各描述性 H 使用同一 `seed=21`，但各自独立初始化，避免一条线的抽样改变另一条线

1A 与 1D 必须独立判定。1A 失败不阻断 1D。

## 配对差值

同一次重抽样必须同时用于预测器和全部对照基线。禁止预测器与基线各自独立重抽样后再做差。

对每一次 replicate `b`：

```text
d_LogLoss_b = LogLoss_challenger_b - LogLoss_baseline_b
d_Brier_b   = Brier_challenger_b   - Brier_baseline_b
```

报告：

- 指标本身的 95% CI
- 上述配对差值的 95% CI

G1 / G2 的 PASS 仍要求：

1. 点估计严格改善
2. Log Loss 与 Brier 的配对差值 95% CI 上界均 `< 0`

ECE 门槛只看点估计 `<= 0.10`，同时报告 ECE 的 CI。ECE 的 CI 使用同一套日期重抽样。

## 禁止

- 用 iid 日抽样或 iid 股票抽样替代本协议
- 根据结果改 L、改算法、改种子、改次数
- 在本包计算 Log Loss、Brier、ECE 或任何 CI
- 训练、拟合基线、回测、改标签、改 Forward、开 Paper/Live
