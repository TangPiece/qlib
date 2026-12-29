"""
Incremental Value 协议设计 —— IV-01 数据可用性审计（只读已归档 recorder，不计算任何 IC / ΔR² / 条件 RankIC）。

检查项：
1. Alpha 冻结清单 --verify 通过；FROZEN_RUN_RESULTS.json sha256 与归档值一致（Alpha 评价未被改动）。
2. 实验 Rolling21D_VolPrice_v1 中按预期 recorder ID 取 A_Ridge 与 B_LSTM seed 0–4，状态 FINISHED，
   params 的模型类 / seed 与任务名一致；LightGBM 不纳入。
3. 每个 recorder 的 pred.pkl / label.pkl 经冻结的 protocol_eval.align_and_assert（R06）通过。
4. Ridge 与每个 LSTM seed 的有效样本键逐行相同、标签逐行相同（同一 280,384 行 / 939 日）。
5. 数据质量（非指标）：每日每个模型预测非常数；每日预测唯一值个数（并列情况）。
6. 记录 pred.pkl / label.pkl 文件 sha256。
输出 IV_DATA_AUDIT.json。
运行（qlib 仓库根目录）：
    .venv/bin/python examples/factor_lab_output/Rolling21D_VolPrice_Incremental_Value_v1/iv_data_audit_v1.py
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent
ALPHA = OUT.parent / "Rolling21D_VolPrice_Spec_v1"
sys.path.insert(0, str(ALPHA))
import protocol_eval as pe  # noqa: E402  冻结评价代码，只读调用 align_and_assert
from evaluate_frozen_runs_v1 import task_name  # noqa: E402  与 Alpha 评价相同的 recorder→任务映射

EXP_NAME, EXP_ID = "Rolling21D_VolPrice_v1", "728530425590033909"
FROZEN_RESULTS_SHA = "b286ee97f249d8db1a088d7932a3bf2d1752a7921e66f64807706d3c22bfe286"
RECORDERS = {
    "A_Ridge": "467a55f10cf8402c84b4bb8e75a5bff3",
    "B_LSTM_seed0": "f9c3b5ae7e8948469d00ad7adb585214",
    "B_LSTM_seed1": "ab0f02b2780e455887c4e2e0afd54ebd",
    "B_LSTM_seed2": "d526e08fc784451bba743ecb752a29e1",
    "B_LSTM_seed3": "71e83e63a16b4e3bb6a9761155dec365",
    "B_LSTM_seed4": "def73d2554f14640b9d81dcae790f052",
}


def sha256(p: Path) -> str:
    """文件 sha256。"""
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> None:
    res: dict = {"scope": "IV-01 data availability only; no IC / Delta_R2 / Conditional_RankIC computed"}

    # 1. Alpha 归档未变
    vr = subprocess.run([sys.executable, str(ALPHA / "freeze_protocol_v1.py"), "--verify"], capture_output=True, text=True)
    res["alpha_freeze_manifest_verify_pass"] = vr.returncode == 0
    res["alpha_frozen_run_results_sha256_match"] = sha256(ALPHA / "FROZEN_RUN_RESULTS.json") == FROZEN_RESULTS_SHA
    assert res["alpha_freeze_manifest_verify_pass"] and res["alpha_frozen_run_results_sha256_match"], "Alpha 归档发生变化"

    import qlib
    from qlib.workflow import R

    qlib.init(provider_uri="~/.qlib/qlib_data/cn_data", region="cn",
              exp_manager={"class": "MLflowExpManager", "module_path": "qlib.workflow.expm",
                           "kwargs": {"uri": "file:" + str(ALPHA / "mlruns"), "default_exp_name": EXP_NAME}})

    ref = pe.load_reference()
    aligned, per = {}, {}
    for task, rid in RECORDERS.items():
        rec = R.get_recorder(recorder_id=rid, experiment_name=EXP_NAME)
        # 2. 状态与任务映射
        assert rec.info["status"] == "FINISHED", f"{task} 非 FINISHED"
        assert task_name(rec.list_params()) == task, f"{rid} 映射不符"
        art = ALPHA / "mlruns" / EXP_ID / rid / "artifacts"
        # 3. R06 对齐（失败抛错）
        df = pe.align_and_assert(rec.load_object("pred.pkl"), rec.load_object("label.pkl"), ref)
        aligned[task] = df
        # 5. 数据质量：每日预测非常数、唯一值个数
        g = df.groupby(level="datetime")["pred"]
        nuniq = g.nunique()
        size = g.size()
        per[task] = {
            "recorder_id": rid, "status": "FINISHED", "r06_pass": True,
            "pred_pkl_sha256": sha256(art / "pred.pkl"), "label_pkl_sha256": sha256(art / "label.pkl"),
            "valid_rows": int(len(df)), "signal_days": int(df.index.get_level_values("datetime").nunique()),
            "pred_nan": int(df["pred"].isna().sum()),
            "days_with_constant_pred": int((nuniq <= 1).sum()),
            "days_with_pred_ties": int((nuniq < size).sum()),
            "max_tied_rows_in_a_day": int((size - nuniq).max()),
        }

    # 4. Ridge 与各 LSTM seed 键 / 标签逐行一致
    base = aligned["A_Ridge"]
    for task in [t for t in RECORDERS if t != "A_Ridge"]:
        df = aligned[task]
        per[task]["keys_identical_to_ridge"] = bool(df.index.equals(base.index))
        per[task]["labels_identical_to_ridge"] = bool((df["label"].to_numpy() == base["label"].to_numpy()).all())
    dc = base.groupby(level="datetime").size()
    res["recorders"] = per
    res["common_sample"] = {"valid_rows": int(len(base)), "signal_days": int(len(dc)),
                            "first_day": str(dc.index.min().date()), "last_day": str(dc.index.max().date()),
                            "daily_n_min": int(dc.min()), "daily_n_median": float(dc.median()), "daily_n_max": int(dc.max())}
    res["lightgbm_included"] = False
    res["all_pass"] = bool(
        all(v["r06_pass"] and v["pred_nan"] == 0 and v["days_with_constant_pred"] == 0 for v in per.values())
        and all(per[t]["keys_identical_to_ridge"] and per[t]["labels_identical_to_ridge"] for t in per if t != "A_Ridge")
        and len(base) == pe.EXPECTED["valid_label_rows"] and len(dc) == pe.EXPECTED["signal_days"]
    )
    (OUT / "IV_DATA_AUDIT.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
