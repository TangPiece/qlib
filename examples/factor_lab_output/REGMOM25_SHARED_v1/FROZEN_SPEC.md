# REGMOM25 共享因子冻结规格

冻结时间：回测启动前。Paper=NO，Live=NO。不改 EP Forward。不搜参。

## 公式（与三腿 `mom_score` 逐字复用，不得改）

- 输入：信号日 T（含 T）及此前共 25 个交易日的 Qlib `$adjclose`
- `y = log(closes)`；`x = 0..24`
- 权重 `linspace(1, 2, 25)` 后归一化；加权线性回归
- `score = (exp(slope * 250) - 1) * max(0, R²)`
- 不足 25 日、任一价格非有限、或价格 `<= 0` → NaN，不入选
- **不**套用白马腿 `score < -1` / `> 10.5` 过滤
- 高分做多；并列时代码升序
- 某信号日有效分数不足 10 → 硬失败，禁止静默填补

## 对账

模块导入时用若干随机 25 日序列核对 `triple_sleeve_wh_etf_sc_hist_v1.mom_score`：有限值绝对差必须为 0，NaN 对 NaN。

## 面板

- 宇宙：CSI300 PIT（`csi300.txt` + 既有 membership 构造）
- 价格：Qlib `$adjclose`
- 列名：小写代码，对齐 EPDELTA 账本
- 日线 only

## 实现

`/Users/900game/Desktop/ai/qlib/examples/regmom25.py`
