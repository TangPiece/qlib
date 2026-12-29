"""
Rolling21D_VolPrice 冻结 OOS 预测 → Qlib 原生组合回测（PortAnaRecord）→ 写入控制台「历史训练结果」。

用户授权的展示用回测（非研究结论、非 Portfolio 阶段裁决）：
- 模型：A_Ridge、A_LightGBM seed 0–4、B_LSTM seed 0–4（Alpha 阶段冻结 recorder，只读 pred.pkl / sig_analysis）
- 资金：10 万、20 万各一条；每 21 个交易日调仓一次（信号日 = OOS 首日起每第 21 个交易日，次日开盘成交）
- 策略：TopkEqualWeightRebalanceStrategy（topk=10 等权，risk_degree 0.95）
- 交易所：deal_price=open（与标签 Ref($open,-1) 一致）、涨跌停 9.5%、买 0.05% / 卖 0.15%、最低 5 元、基准 SH000300
- 回测区间：2023-01-03 至 2026-11-19
不修改 Alpha 冻结 recorder / mlruns：回测写入本包独立 mlruns；控制台 JSON 写入 examples/console/data/runs。
Paper = NO，Live = NO，不改 EP Forward。

运行（qlib 仓库根目录）：
    .venv/bin/python examples/factor_lab_output/Rolling21D_VolPrice_Console_Backtest_v1/run_console_backtest_v1.py
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

OUT = Path(__file__).resolve().parent
EXAMPLES = OUT.parents[1]
ALPHA = OUT.parent / "Rolling21D_VolPrice_Spec_v1"
ART = ALPHA / "mlruns" / "728530425590033909"
CONSOLE_RUNS = EXAMPLES / "console" / "data" / "runs"
sys.path.insert(0, str(OUT))
sys.path.insert(0, str(EXAMPLES / "benchmarks" / "LightGBM"))

EXP = "Rolling21D_VolPrice_Console_Backtest_v1"
FROZEN_RESULTS_SHA = "b286ee97f249d8db1a088d7932a3bf2d1752a7921e66f64807706d3c22bfe286"
TASKS = {
    "A_Ridge": "467a55f10cf8402c84b4bb8e75a5bff3",
    "A_LightGBM_seed0": "a2fb7f6382ad40faa00058842d9e712a",
    "A_LightGBM_seed1": "ec12a1d19f7447b3afaa63967c0cc3b7",
    "A_LightGBM_seed2": "5f7b1f2403b347f7a9a124606c76787a",
    "A_LightGBM_seed3": "e90e0a7d71204c118b053071ff4624d3",
    "A_LightGBM_seed4": "a0251bd9e05e4cf5ba424d61c98d1629",
    "B_LSTM_seed0": "f9c3b5ae7e8948469d00ad7adb585214",
    "B_LSTM_seed1": "ab0f02b2780e455887c4e2e0afd54ebd",
    "B_LSTM_seed2": "d526e08fc784451bba743ecb752a29e1",
    "B_LSTM_seed3": "71e83e63a16b4e3bb6a9761155dec365",
    "B_LSTM_seed4": "def73d2554f14640b9d81dcae790f052",
}
CAPITALS = [(100_000, "10w"), (200_000, "20w")]
STEP, TOPK = 21, 10
BT_START, BT_END = "2023-01-03", "2026-11-19"


def sha256(p: Path) -> str:
    """文件 sha256。"""
    return hashlib.sha256(p.read_bytes()).hexdigest()


def port_config(account: int) -> dict:
    """PortAnaRecord 配置：自定义等权调仓策略 + Qlib 原生 SimulatorExecutor / Exchange。"""
    return {
        "strategy": {
            "class": "TopkEqualWeightRebalanceStrategy",
            "module_path": "topk_equal_weight_strategy",
            "kwargs": {"signal": "<PRED>", "topk": TOPK},
        },
        "backtest": {
            "start_time": BT_START,
            "end_time": BT_END,
            "account": account,
            "benchmark": "SH000300",
            "exchange_kwargs": {"codes": "csi300", "limit_threshold": 0.095, "deal_price": "open",
                                "open_cost": 0.0005, "close_cost": 0.0015, "min_cost": 5},
        },
    }


def rebalance_signal(pred: pd.DataFrame) -> tuple[pd.DataFrame, list]:
    """只保留 OOS 首个信号日起每第 21 个交易日的截面预测（固定起点 0，不搜索起点）。"""
    days = sorted(pred.index.get_level_values("datetime").unique())
    keep = days[::STEP]
    return pred[pred.index.get_level_values("datetime").isin(keep)], keep


def main() -> None:
    t0 = time.time()
    # 前置：Alpha 冻结件未变
    vr = subprocess.run([sys.executable, str(ALPHA / "freeze_protocol_v1.py"), "--verify"], capture_output=True, text=True)
    assert vr.returncode == 0, "Alpha 冻结清单校验失败"
    assert sha256(ALPHA / "FROZEN_RUN_RESULTS.json") == FROZEN_RESULTS_SHA, "Alpha 结果文件已变化"

    import qlib
    from qlib.workflow import R
    from qlib.workflow.record_temp import PortAnaRecord

    import export_positions_view as epv

    qlib.init(provider_uri="~/.qlib/qlib_data/cn_data", region="cn",
              exp_manager={"class": "MLflowExpManager", "module_path": "qlib.workflow.expm",
                           "kwargs": {"uri": "file:" + str(OUT / "mlruns"), "default_exp_name": EXP}})
    name_map = epv.load_or_build_name_map(epv.NAME_MAP_PATH)
    intervals = epv.load_industry_intervals(epv.DEFAULT_INDUSTRY_MAP)

    rows = []
    for task, rid in TASKS.items():
        art = ART / rid / "artifacts"
        pred = pd.read_pickle(art / "pred.pkl")  # 冻结预测，只读
        label = pd.read_pickle(art / "label.pkl")
        ic, ric = pd.read_pickle(art / "sig_analysis" / "ic.pkl"), pd.read_pickle(art / "sig_analysis" / "ric.pkl")
        sub, keep = rebalance_signal(pred)
        for account, tag in CAPITALS:
            exp_name = f"Rolling21D_VolPrice_{task}_{tag}_top{TOPK}_21d"
            with R.start(experiment_name=EXP, recorder_name=exp_name):
                rec = R.get_recorder()
                rec.log_params(source_recorder_id=rid, source_pred_sha256=sha256(art / "pred.pkl"), task=task,
                               account=account, topk=TOPK, rebalance_step=STEP, n_rebalance_signals=len(keep),
                               strategy="TopkEqualWeightRebalanceStrategy", deal_price="open")
                # PortAnaRecord 依赖 SignalRecord 的 pred.pkl + label.pkl 均存在，label 原样复制冻结工件
                rec.save_objects(**{"pred.pkl": sub, "label.pkl": label})
                # 控制台 IC 卡片沿用 Alpha 阶段 SigAnaRecord 的全日度 IC / Rank IC
                rec.save_objects(artifact_path="sig_analysis", **{"ic.pkl": ic, "ric.pkl": ric})
                PortAnaRecord(rec, port_config(account), risk_analysis_freq="day").generate()
                rec_id = rec.id
            # 导出为控制台 *_positions.json（复用 export_positions_view 的日结构与指标）
            positions = rec.load_object(epv.POSITIONS_ARTIFACT)
            _, days = epv.build_day_frames(positions, name_map=name_map, industry_intervals=intervals)
            metrics = epv.collect_metrics(rec)
            payload = {
                "exp_name": exp_name, "recorder_id": str(rec_id),
                "start": days[0]["date"] if days else "", "end": days[-1]["date"] if days else "",
                "first_account_value": days[0]["account_value"] if days else None,
                "last_account_value": days[-1]["account_value"] if days else None,
                "metrics": metrics, "yearly_excess": epv.collect_yearly_excess(rec), "days": days,
                "paper": False, "live": False,
                "note": "Rolling21D_VolPrice 冻结 OOS 预测的展示用回测（用户授权）；非研究结论、非 Portfolio 阶段裁决",
                "source": {"alpha_experiment": "Rolling21D_VolPrice_v1", "source_recorder_id": rid, "task": task,
                           "rebalance_every_trading_days": STEP, "topk": TOPK, "weighting": "equal",
                           "deal_price": "open", "backtest_mlruns_experiment": EXP},
            }
            CONSOLE_RUNS.mkdir(parents=True, exist_ok=True)
            (CONSOLE_RUNS / f"{exp_name}_positions.json").write_text(
                json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf-8")
            # 列表摘要行：资金 · topk · h21
            (CONSOLE_RUNS / f"{exp_name}_train_profile.json").write_text(json.dumps({
                "exp_name": exp_name, "default_exp_name": exp_name, "model": task, "yaml": None,
                "account": account, "account_tag": tag, "topk": TOPK, "n_drop": None, "position_tag": None,
                "horizon": STEP, "handler": "Rolling21D_VolPrice", "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            ewc = metrics["port"]["excess_with_cost"]
            row = {"exp_name": exp_name, "recorder_id": str(rec_id), "task": task, "account": account,
                   "first_value": payload["first_account_value"], "last_value": payload["last_account_value"],
                   "excess_ann_with_cost": ewc.get("annualized_return"), "excess_ir_with_cost": ewc.get("information_ratio"),
                   "excess_mdd_with_cost": ewc.get("max_drawdown"), "rank_ic": metrics.get("Rank IC"), "days": len(days)}
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)

    (OUT / "CONSOLE_BACKTEST_RESULTS.json").write_text(json.dumps(
        {"experiment": EXP, "backtest": {"start": BT_START, "end": BT_END, "step": STEP, "topk": TOPK},
         "rows": rows, "runtime_sec": round(time.time() - t0, 1)}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("done", round(time.time() - t0, 1))


if __name__ == "__main__":
    main()
