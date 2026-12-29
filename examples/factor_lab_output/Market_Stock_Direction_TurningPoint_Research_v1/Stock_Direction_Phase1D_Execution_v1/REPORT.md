# Stock_Direction_Phase1D_Execution_v1

- 授权：`AUTHORIZED_PHASE1D_ONLY`
- G0=PASS；G4=PASS
- D1 线级：**CONDITIONAL**；D2 线级：**CONDITIONAL**
- D1 与 D2 独立判定，不合并总 PASS
- Paper=NO；Live=NO；Forward 未改；父标签未改
- 仅拟合 B0–B3；未训练额外模型；未重跑 1A
- OOS 预测评价：D1 未执行；D2 未执行

## 必须区分

| 问题 | D1 绝对方向 | D2 相对方向 |
|---|---|---|
| 预测能力是否成立 | 未成立。G1=CONDITIONAL | 未成立。G1=CONDITIONAL |
| 相对 B1/B2/B3 增量 | G2=FAIL，`NO_DEMONSTRATED_INCREMENTAL_VALUE` | 同左 |
| 时间稳定性 | G3=`PASS_WITH_MODEL_DIFFERENCES` | 同左 |
| 下一阶段资格 | 不具备交易/组合资格 | 同左 |

## G0

- 标签行 717992
- H=21 Validation：D1/D2 均为 138911，与此前核对一致
- 个股 Trend_21 缺失 2640，按回退规则处理，未填标签

H=21 类别：

- D1 Train：UP 136031 / DOWN 140556 / FLAT 141；Validation：UP 60629 / DOWN 78199 / FLAT 83
- D2 Train：RELATIVE_UP 118346 / RELATIVE_DOWN 158382 / RELATIVE_FLAT 0；Validation：67807 / 71104 / 0

样本数 Train / Validation / OOS 计数：

- H1：284769 / 145037 / 286995
- H5：282816 / 143762 / 285673
- H10：280739 / 142211 / 284053
- H21：276728 / 138911 / 280674
- H42：269455 / 132622 / 274322
- H63：262459 / 126310 / 267997

OOS 数量只作样本记录。

## H=21 Validation 主结果（股票-日等权）

### D1

| 基线 | Log Loss | Brier | ECE | G1 |
|---|---:|---:|---:|---|
| B0 | 0.695836 | 0.498662 | 0.055024 | — |
| B1 | 0.695352 | 0.498205 | 0.006696 | CONDITIONAL |
| B2 | 0.700780 | 0.503572 | 0.043117 | FAIL |
| B3 | 0.696359 | 0.499271 | 0.002233 | FAIL |

B1−B0 Log Loss CI [-0.001979, 0.001111]；Brier CI [-0.001949, 0.001134]。点估计略好，CI 跨 0。  
B3 虽 ECE 很低，但 Log Loss 与 Brier 差于 B0，且差值 CI 下界大于 0。

### D2

| 基线 | Log Loss | Brier | ECE | G1 |
|---|---:|---:|---:|---|
| B0 | 0.700269 | 0.507032 | 0.060468 | — |
| B1 | 0.700255 | 0.507014 | 0.059809 | CONDITIONAL |
| B2 | 0.698669 | 0.505442 | 0.053114 | CONDITIONAL |
| B3 | 0.701261 | 0.507978 | 0.059808 | FAIL |

B2−B0 Log Loss CI [-0.003723, 0.000152]；改善未获统计确认。  
B3 在 D2 上差于 B0、B1、B2。

## G2 配对

- D1：B3 对 B1 FAIL；B3 对 B2 点估计更好但 CI 跨 0
- D2：B3 对 B1 FAIL；B3 对 B2 FAIL
- 无额外挑战者，线级 G2 不得 PASS

## G3

- D1：B1 PASS（两年均优于 B0）；B2 PASS；B3 FAIL（两年均未优于 B0）
- D2：B1 PASS；B2 PASS；B3 FAIL

## Bootstrap

circular block；按交易日抽样并保留当日全部股票；L(H)=H；H=21 时 L=21；B=1000；seed=21；numpy 2.0.2 PCG64。复现记录已保存。

## 偏离

- 本次仅授权 B0–B3，G2 无外部挑战者
- D2 无 RELATIVE_FLAT；平滑概率仅为先验
- 预测能力或校准改善不代表可交易 Alpha
