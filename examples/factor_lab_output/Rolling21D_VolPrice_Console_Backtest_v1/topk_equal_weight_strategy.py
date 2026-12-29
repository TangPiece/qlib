"""
调仓日等权持有 Top K 的 Qlib 权重策略（供 PortAnaRecord 原生回测使用）。

只在信号存在的日子调仓：信号只保留每 21 个交易日一次的预测，其余日期 get_signal 返回 None，
WeightStrategyBase 直接返回空决策 → 持仓不动。成本、涨跌停、停牌、整手均由 Qlib Exchange 处理。
不用 TopkDropoutStrategy(n_drop=topk)：本仓库 plan_topk_dropout 的 bottom 卖出会连续卖满 n_drop 只持仓，
n_drop = topk 时会把全部持仓换成「未持有的最高分」，不是调仓到 Top K。
"""

from __future__ import annotations

from qlib.backtest.decision import OrderDir
from qlib.contrib.strategy.signal_strategy import WeightStrategyBase


class TopkEqualWeightRebalanceStrategy(WeightStrategyBase):
    """调仓日目标：分数最高的 topk 只等权；risk_degree 控制总仓位（Qlib 默认 0.95）。"""

    def __init__(self, *, topk: int = 10, **kwargs):
        super().__init__(**kwargs)
        self.topk = topk

    def generate_target_weight_position(self, score, current, trade_start_time, trade_end_time):
        """
        按分数从高到低选 topk：已持有的直接保留资格；未持有的需当日可买（非停牌、非涨停），
        避免把资金分给买不进的股票。返回 {instrument: weight}，权重和为 1（再乘 risk_degree）。
        """
        if isinstance(score, type(None)):
            return {}
        if hasattr(score, "columns"):
            score = score.iloc[:, 0]
        held = set(current.get_stock_list())
        picks = []
        for code in score.dropna().sort_values(ascending=False).index:
            if code in held or self.trade_exchange.is_stock_tradable(
                stock_id=code, start_time=trade_start_time, end_time=trade_end_time, direction=OrderDir.BUY
            ):
                picks.append(code)
            if len(picks) >= self.topk:
                break
        return {code: 1.0 / len(picks) for code in picks} if picks else {}
