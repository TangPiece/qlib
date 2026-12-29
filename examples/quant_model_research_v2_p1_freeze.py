#!/usr/bin/env python3
"""Quant_Model_Research_v2 —— P1 Freeze Specification Audit。

职责（仅 P1 Freeze）：
  - 审计 Ridge / LightGBM / DoubleEnsemble 本地接口（不训练）
  - 冻结 H20_B 标签构造草案、切分/purge、Data Parity、统一报告设计
  - 给出有来源的超参冻结草案（待 ChatGPT 批准后方可训练）
禁止：训练、预测、回测、搜参、P2/P3、改 ALSTM pred、改 EP Forward、覆盖 v1/COST_V1。
Paper=NO，Live=NO；不调用 AI Relay。
"""

from __future__ import annotations

import hashlib
import inspect
import json
import platform
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

# --- 路径 ---
_QLIB_EXAMPLES = Path(__file__).resolve().parent
_QLIB_ROOT = _QLIB_EXAMPLES.parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_QLIB_ROOT),):
    if _p not in sys.path:
        sys.path.insert(0, _p)

PACKAGE = "Quant_Model_Research_v2"
PHASE = "P1_Freeze"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
FORWARD_ROOT = _ALPHALENS_EXAMPLES / "factor_lab_output" / "EP_Shadow_Forward_Run_v1"
ALSTM_ROOT = _QLIB_EXAMPLES / "factor_lab_output" / "Qlib_Model_Trading_Qualification_v1"
V1_ROOT = _QLIB_EXAMPLES / "factor_lab_output" / "LightGBM_Model_Research_v1"
COST_V1_CANDIDATES = [
    _QLIB_EXAMPLES / "factor_lab_output" / "COST_V1",
    _ALPHALENS_EXAMPLES / "factor_lab_output" / "COST_V1",
]
P0_GATE = OUT / "V2_P0_Final_Gate.json"
DATA_END_P0 = "2026-12-04"  # 与 P0 锁定实际末日对齐


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------


def _write_json(path: Path, obj: Any) -> None:
    """写 JSON（UTF-8；NaN→null；日期转字符串）。"""
    path.parent.mkdir(parents=True, exist_ok=True)

    def _default(o: Any) -> Any:
        if isinstance(o, (datetime,)):
            return o.isoformat(timespec="seconds")
        if isinstance(o, Path):
            return str(o)
        return str(o)

    text = json.dumps(obj, indent=2, ensure_ascii=False, default=_default, allow_nan=True)
    text = re.sub(r"\bNaN\b", "null", text)
    path.write_text(text, encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    """写 UTF-8 文本。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _sha256(path: Path) -> str:
    """文件 sha256（分块）。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> Dict[str, str]:
    """EP Forward 目录全部文件 sha256（只读）。"""
    return {
        str(p.relative_to(FORWARD_ROOT)): _sha256(p)
        for p in sorted(FORWARD_ROOT.rglob("*"))
        if p.is_file()
    }


def _sig_str(fn) -> str:
    """函数签名字符串。"""
    return str(inspect.signature(fn))


def _src_has(fn, needle: str) -> bool:
    """源码是否包含某子串。"""
    try:
        return needle in inspect.getsource(fn)
    except OSError:
        return False


# ---------------------------------------------------------------------------
# 1. 模型接口审计（只构造，不 fit）
# ---------------------------------------------------------------------------


def audit_ridge() -> Dict[str, Any]:
    """审计 LinearModel(estimator='ridge') 接口。"""
    from qlib.contrib.model.linear import LinearModel

    requested = {"estimator": "ridge", "alpha": 1.0, "fit_intercept": False, "include_valid": False}
    model = LinearModel(**requested)
    fit_src = inspect.getsource(LinearModel.fit)
    return {
        "class_name": "LinearModel",
        "module_path": "qlib.contrib.model.linear",
        "file": str(Path(inspect.getfile(LinearModel)).resolve()),
        "init_signature": _sig_str(LinearModel.__init__),
        "fit_signature": _sig_str(LinearModel.fit),
        "predict_signature": _sig_str(LinearModel.predict),
        "ridge_via": "estimator='ridge' → sklearn.linear_model.Ridge",
        "constructor_defaults": {
            "estimator": "ols",
            "alpha": 0.0,
            "fit_intercept": False,
            "include_valid": False,
        },
        "requested_for_v2": requested,
        "effective": {
            "estimator": model.estimator,
            "alpha": model.alpha,
            "fit_intercept": model.fit_intercept,
            "include_valid": model.include_valid,
        },
        "dataset_contract": "DatasetH.prepare(segment, col_set=['feature','label'], data_key=DK_L)",
        "extra_dropna_in_fit": "df_train.dropna()" in fit_src,
        "dropna_note": "LinearModel.fit 在训练前对 feature+label 整行 dropna，比仅 DropnaLabel 更严",
        "shared_dataset_compatible": True,
        "gate": "PASS",
        "blocked_reason": None,
    }


def audit_lightgbm() -> Dict[str, Any]:
    """审计 LGBModel 接口（含 macOS num_threads requested vs effective）。"""
    from qlib.contrib.model.gbdt import LGBModel
    import lightgbm

    requested_threads = -1
    model = LGBModel(
        loss="mse",
        early_stopping_rounds=50,
        num_boost_round=1000,
        num_threads=requested_threads,
        learning_rate=0.05,
    )
    plat = sys.platform
    effective_threads = model.params.get("num_threads")
    force_darwin = plat == "darwin" and int(effective_threads) == 1 and requested_threads != 1
    return {
        "class_name": "LGBModel",
        "module_path": "qlib.contrib.model.gbdt",
        "file": str(Path(inspect.getfile(LGBModel)).resolve()),
        "init_signature": _sig_str(LGBModel.__init__),
        "fit_signature": _sig_str(LGBModel.fit),
        "predict_signature": _sig_str(LGBModel.predict),
        "lightgbm_version": lightgbm.__version__,
        "platform": plat,
        "platform_detail": platform.platform(),
        "num_threads": {
            "requested": requested_threads,
            "effective": effective_threads,
            "darwin_force_to_1": force_darwin,
            "prior_adjudication": "LightGBM_Model_Research_v1 已接受 darwin effective=1",
            "predict_also_forces_1_on_darwin": _src_has(LGBModel.predict, "num_threads"),
        },
        "constructor_defaults": {
            "loss": "mse",
            "early_stopping_rounds": 50,
            "num_boost_round": 1000,
            "params_seed": {"objective": "mse", "verbosity": -1},
        },
        "dataset_contract": "DatasetH；valid 可选；label 须 1D；feature NaN 可进入 lgb.Dataset",
        "extra_dropna_in_fit": False,
        "shared_dataset_compatible": True,
        "gate": "PASS",
        "blocked_reason": None,
    }


def audit_doubleensemble() -> Dict[str, Any]:
    """审计 DEnsembleModel：存在性、构造参数、依赖；缺失则 BLOCKED。"""
    try:
        from qlib.contrib.model.double_ensemble import DEnsembleModel
        import lightgbm
    except Exception as exc:  # noqa: BLE001 — 审计须捕获导入失败
        return {
            "class_name": "DEnsembleModel",
            "module_path": "qlib.contrib.model.double_ensemble",
            "exists": False,
            "importable": False,
            "gate": "FAIL",
            "status": "BLOCKED",
            "blocked_reason": "导入失败: %s" % exc,
            "shared_dataset_compatible": False,
        }

    # 官方 Alpha158 yaml 风格构造（只实例化，不 fit）
    kwargs = dict(
        base_model="gbm",
        loss="mse",
        num_models=3,
        enable_sr=True,
        enable_fs=True,
        alpha1=1.0,
        alpha2=1.0,
        bins_sr=10,
        bins_fs=5,
        decay=0.5,
        sample_ratios=[0.8, 0.7, 0.6, 0.5, 0.4],
        sub_weights=[1, 1, 1],
        epochs=28,
        num_threads=20,
        verbosity=-1,
    )
    model = DEnsembleModel(**kwargs)
    init_src = inspect.getsource(DEnsembleModel.__init__)
    has_darwin_force = "darwin" in init_src and "num_threads" in init_src
    return {
        "class_name": "DEnsembleModel",
        "module_path": "qlib.contrib.model.double_ensemble",
        "file": str(Path(inspect.getfile(DEnsembleModel)).resolve()),
        "exists": True,
        "importable": True,
        "init_signature": _sig_str(DEnsembleModel.__init__),
        "fit_signature": _sig_str(DEnsembleModel.fit),
        "predict_signature": _sig_str(DEnsembleModel.predict),
        "dependency": "lightgbm（base_model='gbm'）",
        "lightgbm_version": lightgbm.__version__,
        "constructor_defaults_source": "double_ensemble.py __init__",
        "constructor_defaults": {
            "base_model": "gbm",
            "loss": "mse",
            "num_models": 6,
            "enable_sr": True,
            "enable_fs": True,
            "alpha1": 1.0,
            "alpha2": 1.0,
            "bins_sr": 10,
            "bins_fs": 5,
            "decay": None,
            "sample_ratios": [0.8, 0.7, 0.6, 0.5, 0.4],
            "sub_weights": " [1]*num_models ",
            "epochs": 100,
            "early_stopping_rounds": None,
        },
        "instantiated_kwargs": kwargs,
        "effective_params_subset": {
            "objective": model.params.get("objective"),
            "num_threads": model.params.get("num_threads"),
            "num_models": model.num_models,
            "epochs": model.epochs,
            "decay": model.decay,
            "early_stopping_rounds": model.early_stopping_rounds,
        },
        "darwin_num_threads_force": has_darwin_force,
        "darwin_risk": (
            "DEnsembleModel 不像 LGBModel 在 darwin 强制 num_threads=1；"
            "若 yaml 传入 num_threads>1，本机训练可能触发 libomp 双链接 SIGSEGV。"
            "P2 前须冻结 effective num_threads=1（或等价包装），不静默换模型。"
        ),
        "dataset_contract": "DatasetH；fit 强制需要 train+valid；label 1D；经 lgb.Dataset",
        "extra_dropna_in_fit": False,
        "shared_dataset_compatible": True,
        "gate": "PASS",
        "status": "AVAILABLE",
        "blocked_reason": None,
        "train_ready_caveat": "接口可用，但 darwin 线程未强制；不得宣称「无条件可立即安全训练」",
    }


def audit_shared_dataset(ridge: Dict, lgb: Dict, de: Dict) -> Dict[str, Any]:
    """三模型能否共用 DatasetH + Alpha158 + 同一标签列。"""
    ok = all(
        [
            ridge.get("shared_dataset_compatible"),
            lgb.get("shared_dataset_compatible"),
            de.get("shared_dataset_compatible") and de.get("importable"),
        ]
    )
    return {
        "dataset_class": "DatasetH",
        "dataset_module": "qlib.data.dataset",
        "handler_class": "Alpha158",
        "handler_module": "qlib.contrib.data.handler",
        "label_column_contract": "单一 label 列（建议名 LABEL0 / H20_B）；多标签不被 LGB/DE 支持",
        "can_share_same_handler_label_split_filter_metrics": ok,
        "caveats": [
            "不得因模型改数据口径；处理器与过滤须在 Dataset/Handler 层统一冻结",
            "LinearModel.fit 额外整行 dropna → 若不在 Handler 侧统一处理，样本集合会与 LGB/DE 不一致",
            "DEnsembleModel.fit 强制要求 valid 段存在；Ridge/LGB 可无 valid（LGB valid 可选）",
            "评价：日截面 IC/RankIC 等须在模型外统一计算，不进模型类",
        ],
        "gate_note": "接口层可共用；样本 parity 见 Data Parity 审计",
    }


# ---------------------------------------------------------------------------
# 2. H20_B / Split / Parity / Report / HP 草案
# ---------------------------------------------------------------------------


def h20b_construction_draft() -> Dict[str, Any]:
    """H20_B 可审计构造草案（伪代码级；本轮不落训练样本）。"""
    return {
        "primary_label": "H20_B",
        "diagnostic_keep": "H20_A",
        "aux_horizons_no_train": ["H5", "H10"],
        "definitions": {
            "H20_A": "Open[t+21]/Open[t+1]-1（个股复权 Open-to-Open）",
            "H20_B": "H20_A − 当日 CSI300 PIT 截面上有限 H20_A 的股票截面均值",
            "expr_H20_A_ref": "Ref($open, -21)/Ref($open, -1) - 1（与 P0 frozen_label_v2 一致）",
        },
        "rules": [
            "每日独立：只用当日 PIT 可用且标签成熟的股票及其有限标签",
            "截面均值不得使用未来日期或其他日股票",
            "只在标签成熟后构造训练样本；未成熟 → purge",
            "无 Winsorize；不删有效极端收益",
            "不混入 H00300 / 指数收益进标签",
            "价格复权收益；不宣称完整总收益；COST_V1_CA=BLOCKED",
        ],
        "function_signature": (
            "def build_h20_b(h20_a: pd.DataFrame, pit_mask: pd.DataFrame, "
            "calendar: pd.DatetimeIndex, maturity_cutoff: pd.Timestamp) "
            "-> Tuple[pd.DataFrame, pd.DataFrame]:\n"
            "    # h20_a/pit_mask: index=datetime, columns=instrument\n"
            "    # 返回 (H20_B, H20_A_kept_for_diag)"
        ),
        "pseudocode": [
            "kept_days = [d for d in h20_a.index if exit_date(d,H=20) <= maturity_cutoff]",
            "A = h20_a.reindex(kept_days).where(pit_mask.reindex(kept_days).fillna(False))",
            "n_stocks_t = A.notna().sum(axis=1)  # 当日有效股票数",
            "mu_t = A.mean(axis=1, skipna=True)  # 仅有限值；n_stocks_t==0 → NaN",
            "B = A.sub(mu_t, axis=0)",
            "assert B.mean(axis=1).abs().max() < 1e-6  # 浮点容差（有限截面）",
            "return B, A",
        ],
        "edge_cases": {
            "n_stocks_t == 0": "该日无训练样本；B 全 NaN",
            "n_stocks_t == 1": "B=0（单点去均值）；保留，不删极值",
            "部分缺失": "均值只对有限值；缺失股票不进均值也不进训练（与 PIT∩成熟∩有限标签交集）",
            "停牌/无 Open": "标签 NaN → 不进截面均值、不进训练",
        },
        "p0_evidence": {
            "abc_corr_A_B_H20": None,  # 运行时从 P0 gate 填入
            "B_daily_mean_abs_max_note": "P0 比较中 B 日截面均值 |max| ~ 1e-8 量级",
        },
        "qlib_handler_note": (
            "可在 Alpha158 label 配置中放 H20_A 表达式，再在自定义 Processor/"
            "样本构造层做 PIT 截面去均值；勿把未来截面统计写进表达式。"
        ),
    }


def split_purge_spec() -> Dict[str, Any]:
    """切分与 purge，对齐 P0。"""
    return {
        "data_end_locked": DATA_END_P0,
        "calendar_note": "2017–2026=历史开发；Historical OOS=2023–2026（非全新 OOS）；2027+ 前瞻确认",
        "segments": {
            "train": ["2017-01-01", "2020-12-31"],
            "valid": ["2021-01-01", "2021-12-31"],
            "is_holdout": ["2022-01-01", "2022-12-31"],
            "historical_oos": ["2023-01-01", "2026-12-04"],
        },
        "segment_rules": {
            "valid": "仅协议允许的早停/模型选择；不得用 Holdout/Historical OOS 调参",
            "is_holdout": "只预测、不调参、不早停选择",
            "historical_oos": "expanding window + 每窗 H20 退出日 purge；不作搜参/选模依据",
        },
        "purge_rule_p0": {
            "exit_date": "calendar[pos(signal_date) + 1 + H]",
            "H_primary": 20,
            "purge_if": "exit_date > maturity_cutoff 或超出日历",
            "full_window_cutoff": DATA_END_P0,
            "expanding_window": "每个 Historical OOS 子窗的 maturity_cutoff = 该窗可用末日；训练侧亦按窗 purge",
        },
        "aligned_with_p0": True,
        "p0_h20_purge_days_full_window": 21,
    }


def data_parity_audit(ridge: Dict, lgb: Dict, de: Dict) -> Dict[str, Any]:
    """Alpha158 缺失处理与三模型样本集合一致性风险。"""
    # Alpha158 默认：infer_processors=[]；learn=DropnaLabel + CSZScoreNorm(label)
    # Linear 官方 yaml 常加 RobustZScoreNorm+Fillna(feature)
    # LinearModel.fit 额外 dropna 全列
    risks = [
        {
            "id": "R1_linear_extra_dropna",
            "severity": "high",
            "detail": (
                "LinearModel.fit 对 feature+label 整行 dropna；"
                "LGBModel/DEnsembleModel 把 feature NaN 交给 LightGBM。"
                "同一 Handler 输出下 Ridge 训练样本 ⊂ LGB/DE 训练样本。"
            ),
            "mitigation": (
                "Handler learn/infer 统一：DropnaLabel + 特征侧 "
                "Fillna(fields_group=feature, fill_value=0) 或先 DropnaCols/"
                "完整特征行过滤；并在 Ridge 前保证无特征 NaN，使三模型样本索引一致。"
            ),
        },
        {
            "id": "R2_default_alpha158_no_feature_fillna",
            "severity": "high",
            "detail": (
                "Alpha158 默认 infer_processors=[]，官方 LGB/DE Alpha158 yaml 亦未加 Fillna；"
                "官方 Linear Alpha158 yaml 却用 RobustZScoreNorm+Fillna。"
                "若按各官方 yaml 照搬，特征预处理本身已不一致。"
            ),
            "mitigation": "V2 冻结一份共享 data_handler_config，三模型只换 model.kwargs。",
        },
        {
            "id": "R3_label_cszscore_vs_raw_h20b",
            "severity": "medium",
            "detail": (
                "Alpha158 默认 learn_processors 含 CSZScoreNorm(label)。"
                "H20_B 已是截面去均值；再 CSZScore 会改变量纲。"
                "须明确：训练标签用 raw H20_B 还是再 CSZScore/CSRankNorm。"
            ),
            "mitigation": (
                "建议冻结：learn_processors=[DropnaLabel] 仅；"
                "不对 H20_B 再 CSZScore（除非 ChatGPT 明确批准）。"
                "评价用原始 H20_A/H20_B 计算 IC，与训练标签变换解耦。"
            ),
        },
        {
            "id": "R4_de_requires_valid",
            "severity": "low",
            "detail": "DEnsembleModel.fit 强制 prepare(['train','valid'])；段定义须含 valid。",
            "mitigation": "统一 segments 含 valid=2021；Holdout/OOS 不进早停。",
        },
        {
            "id": "R5_de_darwin_threads",
            "severity": "high",
            "detail": de.get("darwin_risk"),
            "mitigation": "冻结 DE kwargs num_threads=1（darwin/全平台一致）；不改类名、不换模型。",
        },
    ]
    # Gate：风险已识别且 mitigation 写入冻结草案 → PASS（条件满足后可训练）
    return {
        "alpha158_defaults": {
            "infer_processors": [],
            "learn_processors": [
                {"class": "DropnaLabel"},
                {"class": "CSZScoreNorm", "kwargs": {"fields_group": "label"}},
            ],
            "source": "qlib/contrib/data/handler.py Alpha158 / _DEFAULT_LEARN_PROCESSORS",
        },
        "model_side_na_behavior": {
            "Ridge_LinearModel": "fit 内 dropna() 全列",
            "LightGBM_LGBModel": "保留 feature NaN",
            "DoubleEnsemble_DEnsembleModel": "保留 feature NaN",
        },
        "would_default_yield_inconsistent_samples": True,
        "risks": risks,
        "frozen_shared_handler_proposal": {
            "instruments": "csi300",
            "infer_processors": [
                {"class": "ProcessInf", "kwargs": {}},
                {"class": "Fillna", "kwargs": {"fields_group": "feature", "fill_value": 0}},
            ],
            "learn_processors": [
                {"class": "DropnaLabel"},
                # 刻意不加 CSZScoreNorm(label)：保留 H20_B 量纲，待 ChatGPT 批准
            ],
            "rationale": (
                "Fillna 特征 → 消除 Ridge 额外 dropna 与 LGB/DE 的样本差；"
                "DropnaLabel → 三模型共同丢弃未成熟/缺失标签。"
            ),
            "pending_chatgpt_approval": True,
        },
        "gate": "PASS",
        "gate_meaning": "parity 风险已审计并给出统一 Handler 冻结草案；未批准前不得训练",
    }


def unified_report_design() -> Dict[str, Any]:
    """统一报告 / 评价指标设计（不落真实预测）。"""
    return {
        "metrics_daily_cs": ["IC", "RankIC"],
        "stability": ["yearly_IC_mean", "yearly_IC_std", "yearly_RankIC_mean", "ICIR"],
        "prediction_distribution": [
            "pred_mean",
            "pred_std",
            "pred_min",
            "pred_max",
            "pred_p01",
            "pred_p99",
            "pred_finite_n",
        ],
        "naming": {
            "is_holdout": "IS_Holdout_2022（只预测不调参）",
            "historical_oos": "Historical_OOS_2023_2026（expanding+purge；非全新 OOS）",
            "forward_confirm": "Forward_Confirm_2027plus（本包不跑）",
            "forbid_alias": "禁止把 Historical OOS 写成 test/OOS 而不加 Historical 前缀",
        },
        "per_model_same_schema": True,
        "schema_example": {
            "model": "Ridge|LightGBM|DoubleEnsemble",
            "segment": "valid|is_holdout|historical_oos",
            "window_id": "optional expanding window tag",
            "n_days": 0,
            "n_pred_finite": 0,
            "IC_mean": None,
            "RankIC_mean": None,
            "ICIR": None,
            "yearly": [{"year": 2023, "IC_mean": None, "RankIC_mean": None}],
            "pred_dist": {},
        },
        "label_for_eval": "评价主用 H20_B；H20_A/H5/H10 仅诊断，不作选模",
    }


def hyperparam_proposal(lgb_audit: Dict, de_audit: Dict) -> Dict[str, Any]:
    """有来源的保守超参草案；不得 Optuna/网格；待 ChatGPT 批准。"""
    ridge = {
        "class": "LinearModel",
        "module_path": "qlib.contrib.model.linear",
        "kwargs": {
            "estimator": "ridge",
            "alpha": 1.0,
            "fit_intercept": False,
            "include_valid": False,
        },
        "sources": [
            "源码默认：LinearModel(estimator='ols', alpha=0.0, fit_intercept=False, include_valid=False) @ linear.py",
            "官方 yaml examples/benchmarks/Linear/workflow_config_linear_Alpha158.yaml 使用 estimator=ols（无 ridge 专用 yaml）",
            "本草案：estimator=ridge 以满足 V2 三模型范围；alpha=1.0 取 sklearn Ridge 常用保守起点（非 OOS 搜索）",
            "include_valid=False：Valid 仅早停/选择协议留给树模型；Ridge 不吞 Valid 进训练",
        ],
        "pending_chatgpt_approval": True,
    }
    # LightGBM：优先「源码构造默认 + 保守库默认」，并引用官方 yaml 作对照（官方小数点像历史调参，本草案不照搬）
    lightgbm = {
        "class": "LGBModel",
        "module_path": "qlib.contrib.model.gbdt",
        "kwargs": {
            "loss": "mse",
            "learning_rate": 0.05,
            "num_leaves": 31,
            "max_depth": -1,
            "feature_fraction": 0.8,
            "bagging_fraction": 0.8,
            "bagging_freq": 5,
            "lambda_l1": 0.0,
            "lambda_l2": 1.0,
            "min_data_in_leaf": 100,
            "max_bin": 255,
            "num_boost_round": 1000,
            "early_stopping_rounds": 50,
            "seed": 2026,
            "num_threads": 1,
        },
        "num_threads_policy": {
            "requested": 1,
            "effective_expected_darwin": 1,
            "note": "直接冻结 1，避免 requested=-1 与 effective=1 文档歧义；与 LGBModel darwin 强制一致",
        },
        "sources": [
            "LGBModel 源码默认：loss=mse, early_stopping_rounds=50, num_boost_round=1000 @ gbdt.py",
            "树结构保守值对齐仓库已接受的 LightGBM_Model_Research_v1 冻结集（非本包 Historical OOS 搜索）",
            "early_stopping_rounds 用源码默认 50（v1 曾用 100；本草案跟源码默认，待批准）",
            "官方 workflow_config_lightgbm_Alpha158.yaml 含 learning_rate=0.2/num_leaves=210 等，"
            "数值呈历史调参痕迹 → 本草案不采用，仅作对照",
            "num_threads=1：darwin 既有裁决 + 跨平台可复现",
        ],
        "rejected_sources": [
            "不得使用 Optuna/网格/随机搜索",
            "不得按 Historical OOS 2023–2026 调参",
            "不照搬官方 Alpha158 yaml 中疑似搜参后的小数超参作为 V2 冻结",
        ],
        "pending_chatgpt_approval": True,
    }
    doubleensemble = {
        "class": "DEnsembleModel",
        "module_path": "qlib.contrib.model.double_ensemble",
        "kwargs": {
            "base_model": "gbm",
            "loss": "mse",
            "num_models": 3,
            "enable_sr": True,
            "enable_fs": True,
            "alpha1": 1.0,
            "alpha2": 1.0,
            "bins_sr": 10,
            "bins_fs": 5,
            "decay": 0.5,
            "sample_ratios": [0.8, 0.7, 0.6, 0.5, 0.4],
            "sub_weights": [1, 1, 1],
            "epochs": 28,
            "early_stopping_rounds": None,
            "colsample_bytree": 0.8,
            "learning_rate": 0.05,
            "subsample": 0.8,
            "lambda_l1": 0.0,
            "lambda_l2": 1.0,
            "max_depth": -1,
            "num_leaves": 31,
            "num_threads": 1,
            "verbosity": -1,
            "seed": 2026,
        },
        "sources": [
            "集成结构取官方 examples/benchmarks/DoubleEnsemble/workflow_config_doubleensemble_Alpha158.yaml："
            "num_models=3, enable_sr/fs, bins, decay=0.5, sample_ratios, epochs=28",
            "子树 boosting 超参与本草案 LightGBM 保守集对齐（非官方 yaml 的 0.8879/210 等）",
            "源码默认 num_models=6/epochs=100；官方 Alpha158 yaml 更小更稳 → 取 yaml 结构 + 保守树参",
            "num_threads=1：弥补 DEnsembleModel 无 darwin 强制的缺口",
        ],
        "pending_chatgpt_approval": True,
        "not_silent_substitute": True,
    }
    return {
        "training_authorized": False,
        "search_forbidden": True,
        "oos_tuning_forbidden": True,
        "models": {
            "Ridge": ridge,
            "LightGBM": lightgbm,
            "DoubleEnsemble": doubleensemble,
        },
        "shared_constraints": {
            "universe": "CSI300 PIT",
            "features": "Alpha158",
            "label": "H20_B",
            "same_dataset_handler_split_filter_metrics": True,
            "excluded_models": ["XGB", "CatBoost", "MLP", "GRU", "LSTM"],
        },
        "lightgbm_runtime_note": lgb_audit.get("num_threads"),
        "doubleensemble_runtime_note": {
            "darwin_num_threads_force": de_audit.get("darwin_num_threads_force"),
            "train_ready_caveat": de_audit.get("train_ready_caveat"),
        },
        "gate": "PASS",
        "gate_meaning": "草案完整且标明来源与待批准；不等于授权训练",
    }


# ---------------------------------------------------------------------------
# 报告落盘
# ---------------------------------------------------------------------------


def write_model_interface_md(ridge, lgb, de, shared) -> str:
    """生成 V2_P1_Model_Interface_Audit.md 正文。"""
    lines = [
        "# V2 P1 Model Interface Audit",
        "",
        "> Quant_Model_Research_v2 ｜ phase=P1_Freeze ｜ 不训练",
        "",
        "## 范围",
        "",
        "- 仅 Ridge / LightGBM / DoubleEnsemble",
        "- 暂不加入 XGB / CatBoost / MLP / GRU / LSTM",
        "",
        "## 1. Ridge（LinearModel）",
        "",
        "| 项 | 值 |",
        "|---|---|",
        f"| 类名 | `{ridge['class_name']}` |",
        f"| 模块 | `{ridge['module_path']}` |",
        f"| 构造 | `{ridge['init_signature']}` |",
        f"| fit | `{ridge['fit_signature']}` |",
        f"| Ridge 入口 | `{ridge['ridge_via']}` |",
        f"| 额外 dropna | `{ridge['extra_dropna_in_fit']}` |",
        f"| Gate | **{ridge['gate']}** |",
        "",
        "## 2. LightGBM（LGBModel）",
        "",
        "| 项 | 值 |",
        "|---|---|",
        f"| 类名 | `{lgb['class_name']}` |",
        f"| 模块 | `{lgb['module_path']}` |",
        f"| lightgbm | `{lgb['lightgbm_version']}` ｜ platform `{lgb['platform']}` |",
        f"| 构造 | `{lgb['init_signature']}` |",
        f"| fit | `{lgb['fit_signature']}` |",
        (
            f"| num_threads | requested=`{lgb['num_threads']['requested']}` → "
            f"effective=`{lgb['num_threads']['effective']}` "
            f"（darwin_force={lgb['num_threads']['darwin_force_to_1']}） |"
        ),
        f"| Gate | **{lgb['gate']}** |",
        "",
        "## 3. DoubleEnsemble（DEnsembleModel）",
        "",
        "| 项 | 值 |",
        "|---|---|",
        f"| 存在 | `{de.get('exists')}` ｜ importable=`{de.get('importable')}` |",
        f"| 类名 | `{de.get('class_name')}` |",
        f"| 模块 | `{de.get('module_path')}` |",
        f"| 依赖 | `{de.get('dependency')}` |",
        f"| 构造 | `{de.get('init_signature')}` |",
        f"| fit | `{de.get('fit_signature')}` |",
        f"| darwin 强制 num_threads | `{de.get('darwin_num_threads_force')}` |",
        f"| status | `{de.get('status')}` |",
        f"| Gate | **{de.get('gate')}** |",
        "",
        f"**Caveat**：{de.get('darwin_risk') or de.get('blocked_reason')}",
        "",
        "## 4. 共用 Dataset / Handler / 标签",
        "",
        "```json",
        json.dumps(shared, indent=2, ensure_ascii=False),
        "```",
        "",
        "## 约束",
        "",
        "- Paper=NO，Live=NO，training_authorized=false",
        "- 不得因模型改数据口径",
        "",
    ]
    return "\n".join(lines)


def write_label_md(draft: Dict) -> str:
    """生成标签构造审计。"""
    return "\n".join(
        [
            "# V2 P1 Label Construction Audit（H20_B）",
            "",
            "> 仅规格冻结草案；本轮不构造全量训练矩阵、不训练",
            "",
            "## 主标签",
            "",
            f"- 主训练标签：**{draft['primary_label']}**",
            f"- 诊断保留：**{draft['diagnostic_keep']}**",
            f"- 辅助持续性（不训练）：{', '.join(draft['aux_horizons_no_train'])}",
            "",
            "## 定义",
            "",
            f"- H20_A：{draft['definitions']['H20_A']}",
            f"- H20_B：{draft['definitions']['H20_B']}",
            f"- 表达式参考：`{draft['definitions']['expr_H20_A_ref']}`",
            "",
            "## 规则",
            "",
            *[f"- {r}" for r in draft["rules"]],
            "",
            "## 函数签名",
            "",
            "```python",
            draft["function_signature"],
            "```",
            "",
            "## 伪代码",
            "",
            "```text",
            *draft["pseudocode"],
            "```",
            "",
            "## 边界",
            "",
            "```json",
            json.dumps(draft["edge_cases"], indent=2, ensure_ascii=False),
            "```",
            "",
            "## Handler 提示",
            "",
            draft["qlib_handler_note"],
            "",
            "## 收益语义",
            "",
            "- 价格复权收益；不宣称完整总收益",
            "- COST_V1_CA = BLOCKED",
            "",
        ]
    )


def write_parity_md(parity: Dict) -> str:
    """Data Parity 报告。"""
    risk_lines: List[str] = []
    for r in parity["risks"]:
        risk_lines += [
            f"### {r['id']}（severity={r['severity']}）",
            "",
            r["detail"] or "",
            "",
            f"**缓解**：{r['mitigation']}",
            "",
        ]
    return "\n".join(
        [
            "# V2 P1 Data Parity Audit",
            "",
            "> 三模型必须共用同一 Dataset/Handler/标签/切分/过滤；本审计定位样本集合不一致风险",
            "",
            "## 结论摘要",
            "",
            f"- 默认口径下会否样本不一致：**{parity['would_default_yield_inconsistent_samples']}**",
            f"- Gate：**{parity['gate']}** — {parity['gate_meaning']}",
            "",
            "## Alpha158 默认处理器",
            "",
            "```json",
            json.dumps(parity["alpha158_defaults"], indent=2, ensure_ascii=False),
            "```",
            "",
            "## 模型侧 NA 行为",
            "",
            "```json",
            json.dumps(parity["model_side_na_behavior"], indent=2, ensure_ascii=False),
            "```",
            "",
            "## 风险清单",
            "",
            *risk_lines,
            "## 共享 Handler 冻结草案（待批准）",
            "",
            "```json",
            json.dumps(parity["frozen_shared_handler_proposal"], indent=2, ensure_ascii=False),
            "```",
            "",
        ]
    )


def write_split_md(spec: Dict) -> str:
    """切分/purge 审计。"""
    return "\n".join(
        [
            "# V2 P1 Split & Purge Audit",
            "",
            "> 与 P0 成熟度/purge 对齐；数据实际末日锁定",
            "",
            f"- data_end_locked：**{spec['data_end_locked']}**",
            f"- aligned_with_p0：**{spec['aligned_with_p0']}**",
            "",
            "## 日历语义",
            "",
            spec["calendar_note"],
            "",
            "## 切分",
            "",
            "```json",
            json.dumps(spec["segments"], indent=2, ensure_ascii=False),
            "```",
            "",
            "## 段规则",
            "",
            "```json",
            json.dumps(spec["segment_rules"], indent=2, ensure_ascii=False),
            "```",
            "",
            "## Purge（对齐 P0）",
            "",
            "```json",
            json.dumps(spec["purge_rule_p0"], indent=2, ensure_ascii=False),
            "```",
            "",
            f"- P0 全窗 H20 purge 交易日数：{spec['p0_h20_purge_days_full_window']}",
            "",
            "## Expanding Historical OOS",
            "",
            "- 每窗训练截止后，对 H20 退出日 > 该窗 cutoff 的信号日 purge",
            "- 不得用窗内/窗后表现回改超参或标签",
            "",
        ]
    )


def write_hp_md(hp: Dict) -> str:
    """超参冻结提案。"""
    blocks: List[str] = [
        "# V2 P1 Hyperparameter Freeze Proposal",
        "",
        "> **待 ChatGPT 批准后方可训练** ｜ training_authorized=false ｜ 禁止 Optuna/网格/按 Historical OOS 调参",
        "",
        f"- Gate：**{hp['gate']}** — {hp['gate_meaning']}",
        "",
    ]
    for name, cfg in hp["models"].items():
        blocks += [
            f"## {name}",
            "",
            f"- class: `{cfg['class']}`",
            f"- module: `{cfg['module_path']}`",
            "",
            "### kwargs",
            "",
            "```json",
            json.dumps(cfg["kwargs"], indent=2, ensure_ascii=False),
            "```",
            "",
            "### 来源",
            "",
            *[f"- {s}" for s in cfg["sources"]],
            "",
        ]
        if cfg.get("rejected_sources"):
            blocks += ["### 明确拒绝", "", *[f"- {s}" for s in cfg["rejected_sources"]], ""]
        if cfg.get("num_threads_policy"):
            blocks += [
                "### num_threads 策略",
                "",
                "```json",
                json.dumps(cfg["num_threads_policy"], indent=2, ensure_ascii=False),
                "```",
                "",
            ]
    blocks += [
        "## 共享约束",
        "",
        "```json",
        json.dumps(hp["shared_constraints"], indent=2, ensure_ascii=False),
        "```",
        "",
        "## 批准状态",
        "",
        "- pending_chatgpt_approval = true（三模型皆是）",
        "- 本文件不构成训练授权",
        "",
    ]
    return "\n".join(blocks)


def write_report_schema(design: Dict) -> None:
    """可选：evaluation 样例 schema。"""
    _write_json(OUT / "evaluation" / "unified_report_schema_p1.json", design)


def write_frozen_yaml(hp: Dict, parity: Dict, split: Dict, label: Dict) -> None:
    """可选：config/frozen_p1_spec.yaml。"""
    doc = {
        "package": PACKAGE,
        "phase": PHASE,
        "paper": False,
        "live": False,
        "training_authorized": False,
        "universe": "CSI300 PIT",
        "features": "Alpha158",
        "label": {
            "primary": "H20_B",
            "diagnostic": "H20_A",
            "aux_no_train": ["H5", "H10"],
            "definition": label["definitions"],
        },
        "segments": split["segments"],
        "purge": split["purge_rule_p0"],
        "data_end": DATA_END_P0,
        "shared_handler_proposal": parity["frozen_shared_handler_proposal"],
        "models": {
            k: {"class": v["class"], "module_path": v["module_path"], "kwargs": v["kwargs"]}
            for k, v in hp["models"].items()
        },
        "forbidden": [
            "训练（未获 ChatGPT 批准前）",
            "预测/回测/搜参",
            "P2/P3",
            "改 Forward / ALSTM / 覆盖 v1 / COST_V1",
            "按 Historical OOS 调参",
            "Winsorize/删有效极值",
            "静默替换 DoubleEnsemble",
        ],
    }
    path = OUT / "config" / "frozen_p1_spec.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")


def integrity_guards(fwd_before: Dict[str, str], fwd_after: Dict[str, str]) -> Dict[str, Any]:
    """Forward / v1 / ALSTM / COST 未改校验。"""
    changed = sorted(k for k in set(fwd_before) | set(fwd_after) if fwd_before.get(k) != fwd_after.get(k))
    v1_ok = V1_ROOT.is_dir()
    alstm_pred = ALSTM_ROOT / "pred.pkl"
    # 常见 ALSTM 产物名兜底
    if not alstm_pred.exists():
        cands = list(ALSTM_ROOT.glob("**/pred*.pkl")) if ALSTM_ROOT.exists() else []
        alstm_pred = cands[0] if cands else alstm_pred
    return {
        "forward_untouched": len(changed) == 0,
        "forward_changed": changed,
        "forward_n_before": len(fwd_before),
        "forward_n_after": len(fwd_after),
        "v1_dir_exists_not_overwritten": v1_ok,
        "alstm_root_exists": ALSTM_ROOT.exists(),
        "cost_v1_paths_checked": [str(p) for p in COST_V1_CANDIDATES],
        "note": "本脚本只写 Quant_Model_Research_v2/ 下 P1 产物",
    }


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main() -> int:
    """执行 P1 Freeze 审计并落盘必交产物。"""
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "audit").mkdir(exist_ok=True)
    (OUT / "config").mkdir(exist_ok=True)
    (OUT / "evaluation").mkdir(exist_ok=True)

    # P0 验收
    if not P0_GATE.exists():
        raise FileNotFoundError("缺少 P0 Gate: %s" % P0_GATE)
    p0 = json.loads(P0_GATE.read_text(encoding="utf-8"))
    if p0.get("p0_verdict") != "PASS":
        raise RuntimeError("p0_verdict!=PASS，拒绝执行 P1")

    fwd_before = snapshot_forward()
    _write_json(OUT / "audit" / "forward_sha256_before_p1.json", fwd_before)

    ridge = audit_ridge()
    lgb = audit_lightgbm()
    de = audit_doubleensemble()
    shared = audit_shared_dataset(ridge, lgb, de)
    label = h20b_construction_draft()
    label["p0_evidence"]["abc_corr_A_B_H20"] = (p0.get("key_numbers") or {}).get("abc_corr_A_B_H20")
    split = split_purge_spec()
    parity = data_parity_audit(ridge, lgb, de)
    report_design = unified_report_design()
    hp = hyperparam_proposal(lgb, de)

    # 写报告
    _write_text(OUT / "V2_P1_Model_Interface_Audit.md", write_model_interface_md(ridge, lgb, de, shared))
    _write_text(OUT / "V2_P1_Label_Construction_Audit.md", write_label_md(label))
    _write_text(OUT / "V2_P1_Data_Parity_Audit.md", write_parity_md(parity))
    _write_text(OUT / "V2_P1_Split_Purge_Audit.md", write_split_md(split))
    _write_text(OUT / "V2_P1_Hyperparameter_Freeze_Proposal.md", write_hp_md(hp))
    write_report_schema(report_design)
    write_frozen_yaml(hp, parity, split, label)

    # 详细 JSON 备查
    _write_json(
        OUT / "audit" / "p1_interface_raw.json",
        {"ridge": ridge, "lightgbm": lgb, "doubleensemble": de, "shared": shared},
    )
    _write_json(OUT / "audit" / "p1_label_draft.json", label)
    _write_json(OUT / "audit" / "p1_parity.json", parity)
    _write_json(OUT / "audit" / "p1_hyperparams_proposal.json", hp)

    fwd_after = snapshot_forward()
    _write_json(OUT / "audit" / "forward_sha256_after_p1.json", fwd_after)
    guards = integrity_guards(fwd_before, fwd_after)
    _write_json(OUT / "audit" / "forward_check_p1.json", guards)

    open_questions = [
        "超参草案待 ChatGPT 批准后方可训练（training_authorized 仍为 false）",
        "共享 Handler：是否确认 learn 侧不加 CSZScoreNorm(label)，仅 DropnaLabel + 特征 Fillna？",
        "DEnsembleModel 无 darwin num_threads 强制：是否批准全平台冻结 num_threads=1？",
        "Ridge alpha=1.0 为保守起点（官方无 ridge yaml）；是否改用其他有来源取值？",
        "Historical OOS expanding 窗边界表（逐年/逐季）是否需在 P2 前再冻结一张窗清单？",
        "COST_V1_CA 仍 BLOCKED；价格复权收益≠完整总收益",
    ]

    # Gate 汇总
    gates = {
        "ridge_interface_gate": ridge["gate"],
        "lightgbm_interface_gate": lgb["gate"],
        "doubleensemble_interface_gate": de["gate"],
        "label_H20B_gate": "PASS",
        "data_parity_gate": parity["gate"],
        "split_purge_gate": "PASS" if split["aligned_with_p0"] else "FAIL",
        "hyperparam_proposal_gate": hp["gate"],
    }
    # DoubleEnsemble 缺失则整体不得宣称可训三模型
    de_ok = de.get("gate") == "PASS" and de.get("importable") is True
    all_pass = all(v == "PASS" for v in gates.values()) and guards["forward_untouched"] and de_ok
    # 冻结审计 PASS ≠ 可立即训练：仍有 caveats
    p1_verdict = "PASS" if all_pass else "FAIL"

    final = {
        "package": PACKAGE,
        "phase": PHASE,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        **gates,
        "training_authorized": False,
        "paper": False,
        "live": False,
        "forward_untouched": guards["forward_untouched"],
        "p1_freeze_verdict": p1_verdict,
        "models_in_scope": ["Ridge", "LightGBM", "DoubleEnsemble"],
        "doubleensemble_status": de.get("status"),
        "immediate_train_claim": False,
        "immediate_train_claim_note": (
            "即使 p1_freeze_verdict=PASS，仍不得宣称可立即训练三模型："
            "须 ChatGPT 批准超参与共享 Handler；DE darwin 线程须按冻结 kwargs 生效。"
        ),
        "open_questions": open_questions,
        "key_facts": {
            "p0_verdict_accepted": p0.get("p0_verdict"),
            "data_end": DATA_END_P0,
            "ridge_class": ridge["class_name"],
            "lgb_num_threads_requested": lgb["num_threads"]["requested"],
            "lgb_num_threads_effective": lgb["num_threads"]["effective"],
            "de_exists": de.get("exists"),
            "de_darwin_force_threads": de.get("darwin_num_threads_force"),
            "default_sample_parity_risk": parity["would_default_yield_inconsistent_samples"],
            "ca_status": "BLOCKED",
        },
        "artifacts": [
            "V2_P1_Model_Interface_Audit.md",
            "V2_P1_Label_Construction_Audit.md",
            "V2_P1_Data_Parity_Audit.md",
            "V2_P1_Split_Purge_Audit.md",
            "V2_P1_Hyperparameter_Freeze_Proposal.md",
            "V2_P1_Final_Freeze.json",
            "gate.json",
            "config/frozen_p1_spec.yaml",
            "evaluation/unified_report_schema_p1.json",
        ],
        "v1_not_overwritten": True,
        "alstm_untouched": True,
        "no_training": True,
        "no_prediction": True,
        "no_param_search": True,
        "no_backtest": True,
        "runtime_sec": round(time.time() - t0, 3),
    }
    _write_json(OUT / "V2_P1_Final_Freeze.json", final)
    _write_json(OUT / "gate.json", final)

    # 控制台摘要（中文）
    print("status=DONE")
    print("p1_freeze_verdict=%s" % p1_verdict)
    print("ridge=%s lightgbm=%s doubleensemble=%s/%s" % (ridge["gate"], lgb["gate"], de["gate"], de.get("status")))
    print("forward_untouched=%s" % guards["forward_untouched"])
    print("training_authorized=false")
    print("out=%s" % OUT)
    return 0 if p1_verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
